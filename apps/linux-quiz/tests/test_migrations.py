import os

from flask_migrate import upgrade
from sqlalchemy import inspect

from linux_quiz import create_app
from linux_quiz.extensions import db


def _fresh_app(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "migrated.db").as_posix())
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    return create_app("testing")


def test_migrations_match_models(monkeypatch, tmp_path):
    if os.environ.get("TEST_DATABASE_URL"):
        return  # the shared Postgres test database already has the model's tables
    application = _fresh_app(monkeypatch, tmp_path)
    with application.app_context():
        upgrade()
        inspector = inspect(db.engine)
        migrated = {t: {c["name"] for c in inspector.get_columns(t)} for t in inspector.get_table_names()}
        migrated.pop("alembic_version")
        models = {t.name: {c.name for c in t.columns} for t in db.metadata.sorted_tables}
        assert migrated == models
        indexes = {i["name"] for i in inspector.get_indexes("attempts")}
        assert "uq_attempt_open" in indexes
        db.engine.dispose()


def test_prepare_runs_upgrade_on_empty_db(monkeypatch, tmp_path):
    if os.environ.get("TEST_DATABASE_URL"):
        return
    application = _fresh_app(monkeypatch, tmp_path)
    runner = application.test_cli_runner()
    result = runner.invoke(args=["ltq", "prepare"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(args=["ltq", "prepare"])
    assert result.exit_code == 0, result.output
    with application.app_context():
        assert "users" in inspect(db.engine).get_table_names()
        db.engine.dispose()
