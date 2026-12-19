from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import engine, get_session
from app.repositories.runs import close_interrupted_saved_runs
from app.routers import runs, signals


@asynccontextmanager
async def lifespan(app):
    with get_session() as session, session.begin():
        close_interrupted_saved_runs(session)
    yield


app = FastAPI(title="InBody Signal KR", lifespan=lifespan)
app.include_router(signals.router)
app.include_router(runs.router)


@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"status": "error", "db": "error"})
    return {"status": "ok", "db": "ok"}
