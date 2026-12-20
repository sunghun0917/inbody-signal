"""실제 나라장터 수집과 현재 판정을 같은 실행으로 기록한다."""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
import json
import logging
from os import getenv
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from time import monotonic

from sqlalchemy.orm import Session

from app.clients import g2b
from app.core.config import G2B_LIVE_DIR, KST, ROOT
from app.core.db import engine
from app.models.tables import CollectionRun
from app.repositories import documents, events, runs
from app.services import discover, extraction, projects, similar
from app.services.ingest import SOURCE, ingest_purchases, ingest_saved
from app.services.judging import judgment_time, save_judgments
from scripts import g2b_attach, g2b_merge


BASELINE = datetime(2026, 12, 18, tzinfo=KST)
CASE_SEARCH_TIMEOUT = 300
logger = logging.getLogger(__name__)
SEARCH_FIELDS = {
    "order_plan": ("사업명", "bizNm"), "pre_spec": ("품명", "prdctClsfcNoNm"),
    "bid_notice": ("공고명", "bidNtceNm"),
}


def _conditions(saved):
    raw = saved / "raw/2026-12-18"
    for kind, (label, field) in SEARCH_FIELDS.items():
        searches = defaultdict(set)
        for path in sorted(raw.glob(f"g2b_{kind}_*.json")):
            data = g2b_merge.read_json(path)
            condition = data["조회조건"]
            terms = searches[data["API"]]
            terms.update((field, word) for word in condition.get(label, ()))
            terms.update(("dtilPrdctClsfcNo", code) for code in condition.get("세부품명번호", ()))
        yield kind, searches


def _month(day, offset):
    index = day.year * 12 + day.month - 1 + offset
    year, month = divmod(index, 12)
    return f"{year:04}{month + 1:02}"


def _order_months(day, offsets):
    for offset in offsets:
        begin, end = _month(day, offset), _month(day, offset + 1)
        if begin[:4] != end[:4]:
            # 발주계획 API는 연도를 넘기는 발주월 범위를 거부한다.
            yield {"orderBgnYm": begin, "orderEndYm": begin}
            begin = end
        yield {"orderBgnYm": begin, "orderEndYm": end}


def _searches(kind, terms, since, until):
    # 1분 단위 API에서 마지막 성공 분을 다시 포함한다.
    start = since.replace(second=0, microsecond=0)
    end = until.replace(second=0, microsecond=0)
    while start <= end:
        stop = min(end, start.replace(hour=23, minute=59) + timedelta(days=6))
        if kind == "order_plan":
            next_month = datetime.strptime(_month(start, 1), "%Y%m").replace(tzinfo=KST)
            stop = min(end, next_month - timedelta(minutes=1), start + timedelta(days=14))
        period = {"inqryBgnDt": start.strftime("%Y%m%d%H%M"), "inqryEndDt": stop.strftime("%Y%m%d%H%M")}
        for field, term in sorted(terms):
            params = period | {field: term}
            if kind == "order_plan":
                offsets = range(-1, 15 - start.month, 2) if field == "dtilPrdctClsfcNo" else (0, 2)
                for months in _order_months(start, offsets):
                    yield params | months
            else:
                yield params | {"inqryDiv": 1}
        start = stop + timedelta(minutes=1)


def _fetch(client, directory, url, searches, errors):
    endpoint = url.rsplit("/", 1)[1]
    service = url.split("/")[-2]
    kind, id_field = g2b_merge.APIS[service]
    rows, conditions, failures = {}, [], []
    succeeded = False
    for params in searches:
        conditions.append(params)
        try:
            for row in client.rows(url, params):
                if "bidNtceNo" in params and row.get("bidNtceNo") != params["bidNtceNo"]:
                    continue
                try:
                    list(g2b_merge.variants(row, kind, id_field))
                except (TypeError, ValueError):
                    errors.append(f"{kind}: 원본 번호 또는 응답 필드 확인 필요")
                    continue
                rows[json.dumps(row, ensure_ascii=False, sort_keys=True)] = row
            succeeded = True
        except g2b.DailyLimit as exc:
            errors.append(f"{kind}: {exc}")
            failures.append({"조건": params, "사유": str(exc)})
            break
        except g2b.ResponseError as exc:
            errors.append(f"{kind}: {exc}")
            failures.append({"조건": params, "사유": str(exc)})
    if conditions:
        suffix = "z_" if "bidNtceNo" in conditions[0] else ""
        g2b_merge.write_json(directory / f"g2b_{suffix}{endpoint}.json", {
            "API": url, "조회조건": conditions, "조회_실패": failures, "자료": list(rows.values()),
        })
    return succeeded, rows.values()


def _read_attachments(saved, output, live, records, purchases):
    # 구매가 공식 번호로 새 단계와 묶여도 같은 파일의 기존 추출을 재사용한다.
    targets = g2b_attach.targets(purchases, records)
    by_stage_link = {(g2b_merge.stage_key(row), row["링크"]): row for row in targets}
    old_links = set()
    for name in (g2b_merge.ATTACHMENTS, "g2b-attachments-ai.json"):
        previous = g2b_merge.read_json(saved / "processed" / name)
        retained = []
        for row in previous["자료"]:
            target = by_stage_link.get((g2b_merge.stage_key(row), row["링크"]))
            if target:
                retained.append(row | {"구매건_id": target["구매건_id"]})
                if name == g2b_merge.ATTACHMENTS and row["상태"] != "미수집":
                    old_links.add(row["링크"])
        g2b_merge.write_json(output / name, previous | {"자료": retained, "건수": len(retained)})
    local = live / "attachments"
    g2b_attach.fetch(local=local, rows=[row for row in targets if row["링크"] not in old_links])
    g2b_attach.build(output, local=local)


def _download(client, saved, live, output, directory, since, until, pending_numbers, ended_numbers, errors):
    succeeded = False
    notices = set()
    copyfile(saved / "processed" / g2b_merge.PURCHASES, output / g2b_merge.PURCHASES)
    for kind, endpoints in _conditions(saved):
        for url, terms in endpoints.items():
            ok, rows = _fetch(client, directory, url, _searches(kind, terms, since, until), errors)
            succeeded |= ok or bool(rows)
            if kind == "bid_notice":
                notices.update(str(row["bidNtceNo"]) for row in rows)
    # 번호로 전체 차수를 다시 확인해 제목이나 검색 조건이 달라진 정정·취소도 받는다.
    goods = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService02/getBidPblancListInfoThng02"
    for url in (goods, goods.replace("Thng", "Servc")):
        lookups = ({"inqryDiv": 2, "bidNtceNo": number} for number in sorted(pending_numbers))
        ok, rows = _fetch(client, directory, url, lookups, errors)
        succeeded |= ok or bool(rows)
    _, _, _, _, purchases = g2b_merge.run(saved / "raw", output, until.date(), extra_raw=live / "raw")
    relevant = {stage["번호"] for purchase in purchases if purchase["구분"] != "제외"
                for stage in purchase["단계"] if stage["종류"] == "입찰공고"}
    contract = g2b_merge.read_json(saved / "raw/2026-12-18/g2b_contract_process.json")["API"]
    contract_numbers = (pending_numbers | (notices & relevant)) - ended_numbers
    for url in (contract, contract.replace("Thng", "Servc")):
        lookups = ({"inqryDiv": 1, "bidNtceNo": number} for number in sorted(contract_numbers))
        ok, rows = _fetch(client, directory, url, lookups, errors)
        succeeded |= ok or bool(rows)
    if not succeeded:
        return False
    _, _, _, records, purchases = g2b_merge.run(saved / "raw", output, until.date(), extra_raw=live / "raw")
    _read_attachments(saved, output, live, records, purchases)
    return succeeded


def start_live(*, bind=engine):
    with Session(bind) as session, session.begin():
        return runs.start_live_run(session, SOURCE)


def collect_live(*, run_id=None, bind=engine, saved=ROOT / "data", live=None, defer=False):
    if run_id is None:
        run_id = start_live(bind=bind)
    if run_id is None:
        return {"status": "실행 중", "error": "이미 수집 중입니다."}
    live = live if live is not None else G2B_LIVE_DIR
    counts = dict.fromkeys(("new_count", "changed_count", "duplicate_count", "failed_count"), 0)
    errors, warnings = [], []
    targets = []
    client = None
    succeeded = False
    try:
        with Session(bind) as session, session.begin():
            runs.lock_ingest(session)
            run = runs.running_run(session, SOURCE, run_id, from_saved=False)
            if run is None:
                raise ValueError("진행 중인 나라장터 실제 수집이 없습니다.")
            until = run.started_at.astimezone(KST)
            last = runs.last_live_success(session, SOURCE)
            since = min(until, last.astimezone(KST) if last else BASELINE)
            pending, ended = events.notice_followups(session, until)
            directory = live / "raw" / f"{until:%Y-%m-%dT%H%M%S%f}-{run_id}"
            directory.mkdir(parents=True, exist_ok=True)
            client = g2b.Client(getenv("DATA_GO_KR_KEY", ""), live, int(getenv("G2B_DAILY_LIMIT", "1000")))
            with TemporaryDirectory(dir=live) as temp:
                output = Path(temp)
                copyfile(saved / "processed/organizations.json", output / "organizations.json")
                succeeded = _download(client, saved, live, output, directory, since, until, pending, ended, errors)
                counts["failed_count"] = len(errors)
                run.query = {"since": since.isoformat(), "until": until.isoformat(), "calls": dict(client.calls)}
                if succeeded:
                    ingest_purchases(session, saved, None, run, counts, errors, warnings, processed=output, live=live,
                                     analysis_targets=targets)
        stats = {} if defer else extraction.analyze(bind, targets)
        with Session(bind) as session, session.begin():
            run = session.get(CollectionRun, run_id)
            if not defer:
                _record_analysis(run, stats, counts, errors)
                save_judgments(session, "현재", judgment_time())
            result = runs.finish_run(run, counts, errors, defer=defer)
            if errors and succeeded:
                result["status"] = "일부 실패"
                if not defer:
                    run.status = result["status"]
    except BaseException as exc:
        with Session(bind) as session, session.begin():
            run = runs.running_run(session, SOURCE, run_id, from_saved=False)
            if run is None:
                raise
            result = runs.finish_run(run, dict.fromkeys(counts, 0) | {"failed_count": 1},
                                     [f"실제 수집 처리 실패 ({type(exc).__name__})"], defer=defer)
        targets = []
        succeeded = False
        if not isinstance(exc, Exception):
            raise
    return result | {"calls": dict(client.calls) if client else {}} | (
        {"analysis_targets": targets, "collected": succeeded} if defer else {}
    )


def _record_analysis(run, stats, counts, errors):
    run.query = (run.query or {}) | stats
    if stats["ai_failed"]:
        errors.append(f"AI 분석 실패 {stats['ai_failed']}건. {stats['ai_stop_reason'] or ''}".strip())
        counts["failed_count"] += stats["ai_failed"]


def start_sources(*, bind=engine, until=None, source=None):
    sources = (SOURCE,) if source == SOURCE else discover.SOURCES if source == "웹" else (SOURCE, *discover.SOURCES)
    saved = set(sources) if until else set(discover.SOURCES) if not getenv("PERPLEXITY_API_KEY") else set()
    with Session(bind) as session, session.begin():
        return runs.start_collection(session, sources, saved, until)


def _collect_case_search(bind, run_id, day):
    deadline = monotonic() + CASE_SEARCH_TIMEOUT
    stats = dict(result_count=0, skipped_count=0, cost_usd=Decimal(0), error=None)
    try:
        with Session(bind) as session, session.begin():
            result = similar.run_case_search(session, "현재", day, save=True, stats=stats, deadline=deadline)
            similar.case_search_time_left(session, deadline)
            runs.record_case_search(session, run_id, stats | {"result_count": len(result),
                                                             "cost_usd": str(stats["cost_usd"])})
    except Exception as error:
        logger.warning("자동 과거 사례 검색 실패 (%s)", type(error).__name__)
        try:
            with Session(bind) as session, session.begin():
                similar.case_search_time_left(session, monotonic() + 1)
                runs.record_case_search(session, run_id, stats | {"error": type(error).__name__,
                                                                 "cost_usd": str(stats["cost_usd"])})
        except Exception as record_error:
            logger.warning("자동 과거 사례 검색 기록 실패 (%s)", type(record_error).__name__)


def collect_sources(*, bind=engine, until=None, source=None, run_ids=None, web_store=None, max_searches=30,
                    purchase_collection=None):
    if run_ids is None:
        run_ids = start_sources(bind=bind, until=until, source=source)
        if run_ids is None:
            return {"status": "실행 중", "error": "이미 수집 중입니다."}
    results, targets = {}, {}
    try:
        if SOURCE in run_ids and not until:
            current = (purchase_collection or collect_live)(bind=bind, run_id=run_ids[SOURCE], defer=True)
            targets[SOURCE] = current.pop("analysis_targets")
            results[SOURCE] = current
        if discover.SEARCH in run_ids:
            web_runs = {name: run_ids[name] for name in discover.SOURCES}
            web_results, keys = discover.discover(web_store, max_searches=max_searches, bind=bind, until=until,
                                                 run_ids=web_runs)
            results.update(web_results)
            with Session(bind) as session:
                for name, urls in keys.items():
                    latest = {doc.key: doc.id for doc in documents.extraction_documents(
                        session, urls, judgment_time(until)
                    )}
                    targets[name] = list(latest.values())
        stats = {name: extraction.analyze(bind, selected, replay=until is not None)
                 for name, selected in targets.items()}
        as_of = judgment_time(until)

        def finish_judgments(session):
            if discover.SEARCH in run_ids:
                projects.build_projects(session, as_of)
            save_judgments(session, "재생" if until else "현재", as_of)

        if until and SOURCE in run_ids:
            results.update(ingest_saved(ROOT / "data", until, bind=bind, run_id=run_ids[SOURCE],
                                        before_finish=finish_judgments))
        with Session(bind) as session, session.begin():
            if not until or SOURCE not in run_ids or results[SOURCE]["status"] == "실패":
                finish_judgments(session)
            for name, result in results.items():
                if name not in stats:
                    continue
                run = session.get(CollectionRun, run_ids[name])
                errors = [result["error"]] if result["error"] else []
                counts = {key: result[key] for key in ("new_count", "changed_count", "duplicate_count", "failed_count")}
                _record_analysis(run, stats[name], counts, errors)
                final = runs.finish_run(run, counts, errors)
                if result.pop("collected", False) and errors:
                    final["status"] = run.status = "일부 실패"
                result.update(final)
    except Exception as error:
        with Session(bind) as session, session.begin():
            for name, run_id in run_ids.items():
                run = session.get(CollectionRun, run_id)
                if run.status != "실행 중":
                    continue
                counts = {key: getattr(run, key) for key in
                          ("new_count", "changed_count", "duplicate_count", "failed_count")}
                counts["failed_count"] += 1
                errors = [run.error] if run.error else []
                results[name] = runs.finish_run(run, counts, errors + [f"판정 처리 실패 ({type(error).__name__})"])
    else:
        if until is None and getenv("OPENAI_API_KEY"):
            _collect_case_search(bind, run_ids.get(discover.SEARCH) or run_ids[SOURCE], as_of.astimezone(KST).date())
    return results
