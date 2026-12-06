import logging
import os
import subprocess

import pytest

from linux_quiz import create_app

APP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")


def test_healthz_ok(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_readyz_checks_database(client):
    assert client.get("/readyz").status_code == 200


def test_readyz_503_when_database_unreachable(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://nobody:x@127.0.0.1:1/none?connect_timeout=1")
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    application = create_app("testing")
    response = application.test_client().get("/readyz")
    assert response.status_code == 503


def test_require_database_refuses_to_start(monkeypatch):
    monkeypatch.setenv("REQUIRE_DATABASE", "true")
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app("production")


def test_ephemeral_mode_without_database_url(caplog):
    with caplog.at_level(logging.WARNING):
        application = create_app("production")
    assert application.config["LTQ_EPHEMERAL_DB"] is True
    assert any("in-memory" in record.getMessage() for record in caplog.records)
    assert application.test_client().get("/readyz").status_code == 200


def _entrypoint_command(env_extra):
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env.update(env_extra)
    result = subprocess.run(
        ["sh", os.path.join(APP_DIR, "entrypoint.sh"), "--print-command"],
        capture_output=True, text=True, env=env, check=True,
    )
    return result.stdout


def test_entrypoint_uses_one_worker_without_database():
    assert "--workers 1 " in _entrypoint_command({})
    assert "--workers 2 " in _entrypoint_command({"DATABASE_URL": "postgresql+psycopg://u:p@db/x"})


def test_entrypoint_runs_prepare_only_when_asked_and_a_database_exists():
    db = {"DATABASE_URL": "postgresql+psycopg://u:p@db/x"}
    assert "ltq prepare" not in _entrypoint_command(db)
    assert "ltq prepare" not in _entrypoint_command({"RUN_PREPARE": "1"})  # no database: nothing to prepare
    lines = _entrypoint_command({**db, "RUN_PREPARE": "1"}).splitlines()
    assert lines[0] == "flask --app wsgi ltq prepare"
    assert lines[1].startswith("gunicorn ")


def test_unknown_path_404(client):
    assert client.get("/does-not-exist").status_code == 404
