"""entrypoint.sh builds the right gunicorn / prepare commands (--print-command shows them without running)."""
import os
import subprocess

APP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")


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


def test_entrypoint_loads_the_gunicorn_config():
    assert "--config gunicorn.conf.py" in _entrypoint_command({})


def test_entrypoint_runs_prepare_only_when_asked_and_a_database_exists():
    db = {"DATABASE_URL": "postgresql+psycopg://u:p@db/x"}
    assert "restock prepare" not in _entrypoint_command(db)
    assert "restock prepare" not in _entrypoint_command({"RUN_PREPARE": "1"})  # no database: nothing to prepare
    lines = _entrypoint_command({**db, "RUN_PREPARE": "1"}).splitlines()
    assert lines[0] == "flask --app wsgi restock prepare"
    assert lines[1].startswith("gunicorn ")
