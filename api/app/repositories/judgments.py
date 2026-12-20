from datetime import datetime, time, timedelta

from sqlalchemy import delete, select, text

from app.core.config import KST
from app.models.tables import Judgment, Product


def _scope(mode, day, rule_version):
    start = datetime.combine(day, time.min, KST)
    return (
        Judgment.mode == mode, Judgment.rule_version == rule_version,
        Judgment.as_of >= start, Judgment.as_of < start + timedelta(days=1),
    )


def saved_judgments(session, mode, day, rule_version):
    return session.scalars(select(Judgment).where(*_scope(mode, day, rule_version))).all()


def save_similar_cases(session, mode, day, rule_version, results):
    rows = {row.event_id: row for row in saved_judgments(session, mode, day, rule_version)
            if row.result == "추가 확인" and row.category == "수요 가능성"}
    if any(result["사건 번호"] not in rows for result in results):
        raise ValueError("검색 결과와 저장된 판정의 사건이 일치하지 않습니다.")
    for result in results:
        rows[result["사건 번호"]].similar_cases = {"cases": result["사례"]}


def judgment_dates(session, rule_version):
    return session.execute(
        select(Judgment.mode, Judgment.as_of).where(Judgment.rule_version == rule_version)
        .distinct().order_by(Judgment.as_of.desc(), Judgment.mode)
    ).all()


def lock_judgments(session, mode, as_of, rule_version):
    day = as_of.astimezone(KST).date()
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:scope))"),
                    {"scope": f"inbody:judge:{mode}:{day}:{rule_version}"})


def replace_judgments(session, mode, as_of, rule_version, rows):
    day = as_of.astimezone(KST).date()
    session.execute(delete(Judgment).where(*_scope(mode, day, rule_version)))
    session.add_all(Judgment(mode=mode, as_of=as_of, rule_version=rule_version, **row) for row in rows)


def get_products(session, ids):
    return {product.id: product for product in session.scalars(select(Product).where(Product.id.in_(ids)))}
