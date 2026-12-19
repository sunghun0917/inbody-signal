import argparse
import json

from sqlalchemy import Engine, inspect, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import ROOT
from app.core.db import engine
from app.models.tables import Base, Product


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


def main():
    parser = argparse.ArgumentParser(description="InBody Signal KR 관리 명령")
    commands = parser.add_subparsers(required=True)
    commands.add_parser("init-db", help="DB 초기화 및 제품 자료 갱신").set_defaults(run=lambda args: init_db(engine))
    args = parser.parse_args()
    try:
        args.run(args)
    except SQLAlchemyError as exc:
        sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
        detail = type(exc).__name__
        if sqlstate:
            detail += f", SQLSTATE {sqlstate}"
        parser.exit(1, f"데이터베이스 작업에 실패했습니다 ({detail}).\n")


if __name__ == "__main__":
    main()
