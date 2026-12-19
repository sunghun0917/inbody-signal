from os import getenv
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import URL


ROOT = Path(__file__).resolve().parents[3]
KST = ZoneInfo("Asia/Seoul")

DATABASE_URL = URL.create(
    "postgresql+psycopg",
    username=getenv("POSTGRES_USER", "inbody"),
    password=getenv("POSTGRES_PASSWORD", "inbody-dev"),
    host=getenv("POSTGRES_HOST", "127.0.0.1"),
    port=int(getenv("POSTGRES_PORT", "5432")),
    database=getenv("POSTGRES_DB", "inbody"),
)
