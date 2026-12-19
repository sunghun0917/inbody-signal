import argparse
from datetime import date
import json
from pathlib import Path

from sqlalchemy import Engine, inspect, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import ROOT
from app.core.db import engine
from app.models.tables import Base, Product
from app.services.ingest import ingest_saved


def init_db(bind: Engine):
    catalog = json.loads((ROOT / "data/reference/inbody_products_kr.json").read_text(encoding="utf-8"))
    categories = {row["code"]: row["name"] for row in catalog["categories"]}
    products = [
        {
            "id": row["id"],
            "name": row["name"],
            "category": categories[row["category_code"]],
            "summary": row["summary"],
            "spec": row["specifications"],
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
    args = parser.parse_args()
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


if __name__ == "__main__":
    main()
