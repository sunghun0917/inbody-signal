import json
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError


def test_table_names_and_column_nullability(connection):
    from app.models.tables import Base

    db = inspect(connection)
    names = {"collection_run", "document", "ai_result", "event", "stage", "judgment", "product"}
    assert set(db.get_table_names(schema="public")) == set(Base.metadata.tables) == names
    for name in names:
        actual = {col["name"]: col["nullable"] for col in db.get_columns(name, schema="public")}
        expected = {col.name: col.nullable for col in Base.metadata.tables[name].columns}
        assert actual == expected


@pytest.mark.parametrize(
    ("category", "result", "summary", "sqlstate"),
    [
        ("구매 이력", "참고", "계약 확인", "23514"),
        ("구매 진행", None, "입찰 확인", "23514"),
        ("구매 진행", "우선 대응", None, "23502"),
    ],
)
def test_judgment_constraints(connection, category, result, summary, sqlstate):
    from app.models.tables import Event, Judgment

    event_id = connection.execute(
        Event.__table__.insert().values(kind="구매", title="검증용 구매").returning(Event.id)
    ).scalar_one()
    with pytest.raises(IntegrityError) as exc:
        connection.execute(Judgment.__table__.insert().values(
            event_id=event_id, mode="현재", as_of="2026-12-19T09:00:00+09:00",
            rule_version="test", category=category, result=result, direction="모름",
            summary=summary, reason="검증용",
        ))
    assert exc.value.orig.sqlstate == sqlstate


def test_duplicate_document_is_rejected(connection):
    from app.core.config import ROOT
    from app.models.tables import CollectionRun, Document

    sample = ROOT / "data/raw/2026-12-17/g2b_bid_notice.json"
    notice = json.loads(sample.read_text(encoding="utf-8-sig"))["자료"][0]
    run_id = connection.execute(
        CollectionRun.__table__.insert()
        .values(source="나라장터", status="성공").returning(CollectionRun.id)
    ).scalar_one()
    insert_document = Document.__table__.insert().values(
        run_id=run_id, source_type="조달 자료",
        key=f"입찰공고:{notice['bidNtceNo']}:{notice['bidNtceOrd']}",
        content_hash="test", status="원문 확인",
    )
    connection.execute(insert_document)
    with pytest.raises(IntegrityError) as exc:
        connection.execute(insert_document)
    assert exc.value.orig.sqlstate == "23505"


def test_init_db_updates_products_without_duplicates(test_engine):
    from app.cli import init_db
    from app.core.config import ROOT
    from app.models.tables import Product

    catalog = json.loads((ROOT / "data/reference/inbody_products_kr.json").read_text(encoding="utf-8"))
    source = catalog["products"]
    first = source[0]
    with test_engine.begin() as conn:
        conn.execute(Product.__table__.update().where(Product.id == first["id"])
                     .values(name="이전 제품명", spec=first["specifications"]))

    init_db(test_engine)
    init_db(test_engine)

    with test_engine.connect() as conn:
        assert set(conn.scalars(select(Product.id))) == {row["id"] for row in source}
        row = conn.execute(select(Product.__table__).where(Product.id == first["id"])).one()
        assert row.name == first["name"]
        assert row.spec == first["specifications"] | {
            "features": first["features"], "result_reports": first["result_reports"],
        }
        assert row.image_url == first["images"]["thumbnail_large"]


def test_scripts_import_without_app_setup():
    api_dir = Path(__file__).resolve().parents[1]
    subprocess.run(
        [sys.executable, "-c", "from scripts.g2b_merge import collect; assert callable(collect)"],
        cwd=api_dir,
        check=True,
    )
