from os import getenv
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import URL


ROOT = Path(__file__).resolve().parents[3]
KST = ZoneInfo("Asia/Seoul")
G2B_LIVE_DIR = Path(getenv("G2B_LIVE_DIR", str(ROOT / "data/local/live")))
WEB_DISCOVER_DIR = Path(getenv("WEB_DISCOVER_DIR", str(ROOT / "data/local/web-discover")))
AI_EXTRACT_DIR = Path(getenv("AI_EXTRACT_DIR", str(ROOT / "data/local/ai-extract")))
G2B_SCHEDULE_ENABLED = getenv("G2B_SCHEDULE_ENABLED", "false").lower() in {"1", "true"}

DATABASE_URL = URL.create(
    "postgresql+psycopg",
    username=getenv("POSTGRES_USER", "inbody"),
    password=getenv("POSTGRES_PASSWORD", "inbody-dev"),
    host=getenv("POSTGRES_HOST", "127.0.0.1"),
    port=int(getenv("POSTGRES_PORT", "5432")),
    database=getenv("POSTGRES_DB", "inbody"),
)
