from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import DATABASE_URL, KST


engine = create_engine(
    DATABASE_URL,
    connect_args={"connect_timeout": 3, "options": f"-c timezone={KST.key} -c search_path=public"},
    pool_pre_ping=True,
    hide_parameters=True,
)


@contextmanager
def get_session():
    with Session(engine) as session:
        yield session
