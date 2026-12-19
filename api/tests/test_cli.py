import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError


def test_init_db_reports_connection_error_without_credentials():
    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        host, port = unavailable.getsockname()
        settings = {
            "POSTGRES_HOST": host,
            "POSTGRES_PORT": str(port),
            "POSTGRES_USER": "private-cli-user",
            "POSTGRES_PASSWORD": "private-cli-password",
            "POSTGRES_DB": "private-cli-db",
        }
        result = subprocess.run(
            [sys.executable, "-m", "app.cli", "init-db"],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, **settings, "PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )

    assert result.returncode == 1
    assert "OperationalError" in result.stderr
    for value in settings.values():
        assert value not in result.stdout + result.stderr


def test_cli_reports_sqlstate_without_statement_or_values(monkeypatch, capsys):
    from app import cli

    def fail_init(_engine):
        raise IntegrityError("private SQL", {"value": "private value"}, UniqueViolation("private detail"))

    monkeypatch.setattr(cli, "init_db", fail_init)
    monkeypatch.setattr(sys, "argv", ["app.cli", "init-db"])

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "IntegrityError" in captured.err
    assert "23505" in captured.err
    assert "private" not in captured.out + captured.err
