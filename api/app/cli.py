import argparse
import asyncio
from datetime import date, datetime
import json
from os import getenv
from pathlib import Path

from sqlalchemy import Engine, inspect, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import KST, ROOT
from app.core.db import engine
from app.models.tables import Base, Product
from app.repositories.cases import case_links
from app.repositories import judgments
from app.services.collect import collect_sources
from app.services.ingest import SOURCE, ingest_saved
from app.services.judging import judgment_time, save_judgments
from app.services.judge import RULE_VERSION
from app.services.similar import case_catalog, import_cases, search_cases, search_targets


def init_db(bind: Engine):
    catalog = json.loads((ROOT / "data/reference/inbody_products_kr.json").read_text(encoding="utf-8"))
    categories = {row["code"]: row["name"] for row in catalog["categories"]}
    products = [
        {
            "id": row["id"],
            "name": row["name"],
            "category": categories[row["category_code"]],
            "summary": row["summary"],
            "spec": (row["specifications"] or {}) | {
                "features": row.get("features") or [],
                "result_reports": row.get("result_reports") or [],
            },
            "url": row["links"]["product_detail"],
            "image_url": row["images"]["thumbnail_large"],
        }
        for row in catalog["products"]
    ]
    with bind.begin() as conn:
        # 여러 초기화가 동시에 빈 스키마를 확인하지 않도록 직렬화한다.
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('inbody:init-db'))"))
        expected = set(Base.metadata.tables)
        existing = expected.intersection(inspect(conn).get_table_names(schema="public"))
        if not existing:
            ddl = (ROOT / "api/migrations/001_init.sql").read_text(encoding="utf-8")
            conn.exec_driver_sql(ddl, execution_options={"no_parameters": True})
        elif existing != expected:
            raise RuntimeError("초기 테이블 7개 중 일부만 존재합니다.")

        if products:
            statement = insert(Product).values(products)
            conn.execute(statement.on_conflict_do_update(
                index_elements=[Product.id],
                set_={col.name: statement.excluded[col.name] for col in Product.__table__.columns if not col.primary_key},
            ))


def _ingest(args):
    result = ingest_saved(args.saved, args.until)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(any(run["failed_count"] for run in result.values()))


def _judge(args):
    as_of = judgment_time(args.as_of)
    with Session(engine) as session, session.begin():
        counts = save_judgments(session, args.mode, as_of)
    print(json.dumps({"mode": args.mode, "as_of": as_of.isoformat(), "counts": counts}, ensure_ascii=False, indent=2))


def _collect(args):
    result = collect_sources(source=args.source)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int("status" in result or any(run["status"] != "성공" for run in result.values()))


def _case_links(session, catalog):
    linked, unresolved = case_links(session, catalog)
    print(json.dumps({"확정 사건": linked, "연결 확인 필요": unresolved}, ensure_ascii=False, indent=2))
    return linked, unresolved


def _import_cases(args):
    catalog = case_catalog()
    with Session(engine) as session, session.begin():
        result = import_cases(session, catalog)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        _, unresolved = _case_links(session, catalog)
    return int(bool(unresolved))


def _index_cases(args):
    from inbody_ai.cases import distinct_documents, index_cases

    catalog = case_catalog()
    keys = list(dict.fromkeys(args.case or catalog))
    unknown = [key for key in keys if key not in catalog]
    if unknown:
        raise ValueError(f"승인된 목록에 없는 사례 번호: {', '.join(unknown)}")
    keys = keys[:args.limit]
    with Session(engine) as session:
        linked, unresolved = _case_links(session, {key: catalog[key] for key in keys})
    if unresolved:
        return 1
    directory = Path(getenv("LIGHTRAG_DIR", str(ROOT / "data/local/lightrag")))
    texts = distinct_documents({key: case["색인할_글"] for key, case in catalog.items()})
    result = asyncio.run(index_cases(directory, {key: texts[key] for key in linked}))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["실패"] or result.get("오류")))


def _search_cases(args):
    directory = Path(getenv("LIGHTRAG_DIR", str(ROOT / "data/local/lightrag")))
    with Session(engine) as session, session.begin():
        if args.save:
            judgments.lock_judgments(session, args.mode, judgment_time(args.as_of), RULE_VERSION)
        if args.query is None:
            targets = search_targets(session, args.mode, args.as_of)
            if args.mode == "재생" and args.as_of == date(2026, 11, 10) and len(targets) != 8:
                raise ValueError(f"재생 검색 대상은 8건이어야 합니다. 현재 {len(targets)}건입니다.")
        else:
            targets = [(None, args.as_of, args.query)]
        result = asyncio.run(search_cases(session, case_catalog(), directory, targets))
        if args.save:
            if [row["사건 번호"] for row in result] != [event for event, _, _ in targets]:
                raise ValueError("일부 소식의 검색 결과가 빠졌습니다.")
            judgments.save_similar_cases(session, args.mode, args.as_of, RULE_VERSION, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("1 이상의 정수를 입력하세요.")
    return number


def _ingest_date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("날짜를 YYYY-MM-DD 형식으로 입력하세요.")


def main():
    parser = argparse.ArgumentParser(description="InBody Signal KR 관리 명령")
    commands = parser.add_subparsers(required=True)
    commands.add_parser("init-db", help="DB 초기화 및 제품 자료 갱신").set_defaults(run=lambda args: init_db(engine))
    ingest = commands.add_parser("ingest", help="저장한 나라장터 자료 적재")
    ingest.add_argument("--saved", type=Path, required=True, help="저장한 data 구조의 폴더")
    ingest.add_argument("--until", type=_ingest_date, help="이 날짜까지 공개된 자료만 적재 (한국 시각)")
    ingest.set_defaults(run=_ingest)
    collect = commands.add_parser("collect", help="나라장터와 웹 수집")
    collect.add_argument("--source", choices=(SOURCE, "웹"))
    collect.set_defaults(run=_collect)
    judge = commands.add_parser("judge", help="기준 시각의 판정을 저장")
    judge.add_argument("--mode", choices=("재생", "현재"), required=True)
    judge.add_argument("--as-of", type=_ingest_date)
    judge.set_defaults(run=_judge)
    commands.add_parser("import-cases", help="과거 웹 사례를 DB에 적재하고 사건 연결을 확인").set_defaults(run=_import_cases)
    index = commands.add_parser("index-cases", help="DB 사건과 연결된 과거 사례 색인")
    index.add_argument("--limit", type=_positive_int)
    index.add_argument("--case", action="append")
    index.set_defaults(run=_index_cases)
    search = commands.add_parser("search-cases", help="정책·사업 소식의 과거 사례 검색")
    search.add_argument("--mode", choices=("재생", "현재"), required=True)
    search.add_argument("--as-of", type=_ingest_date, required=True)
    search.add_argument("--query")
    search.add_argument("--save", action="store_true", help="검색 결과를 판정에 저장")
    search.set_defaults(run=_search_cases)
    args = parser.parse_args()
    if args.run is _search_cases and args.save and args.query is not None:
        search.error("--save와 --query는 함께 쓸 수 없습니다.")
    if args.run is _judge:
        if args.mode == "재생" and (args.as_of is None or args.as_of > datetime.now(KST).date()):
            judge.error("재생은 오늘까지의 기준일을 --as-of로 지정하세요.")
        if args.mode == "현재" and args.as_of is not None:
            judge.error("현재 판정은 명령을 실행한 시각을 사용합니다.")
    try:
        exit_code = args.run(args)
        if exit_code:
            parser.exit(exit_code)
    except SQLAlchemyError as exc:
        sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
        detail = type(exc).__name__
        if sqlstate:
            detail += f", SQLSTATE {sqlstate}"
        parser.exit(1, f"데이터베이스 작업에 실패했습니다 ({detail}).\n")
    except ValueError as exc:
        if args.run not in (_import_cases, _index_cases, _search_cases):
            raise
        parser.exit(1, f"사례 처리 실패. {exc}\n")


if __name__ == "__main__":
    main()
