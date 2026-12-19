import asyncio
import logging
import socket

from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine


async def get_health(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        return await client.get("/health")


def test_health_queries_database(monkeypatch, test_engine):
    from app import main

    monkeypatch.setattr(main, "engine", test_engine)
    response = asyncio.run(get_health(main.app))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


def test_connection_failure_hides_connection_details(monkeypatch, caplog):
    from app import main

    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        host, port = unavailable.getsockname()
        engine = create_engine(
            f"postgresql+psycopg://private-user:private-password@{host}:{port}/private-db",
            connect_args={"connect_timeout": 2},
        )
        monkeypatch.setattr(main, "engine", engine)
        caplog.set_level(logging.DEBUG)
        try:
            response = asyncio.run(get_health(main.app))
        finally:
            engine.dispose()

    assert response.status_code == 503
    assert response.json() == {"status": "error", "db": "error"}
    for secret in ("private-user", "private-password", "private-db", f"{host}:{port}"):
        assert secret not in response.text
        assert secret not in caplog.text
