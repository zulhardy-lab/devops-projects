"""Shared fixtures. Every test gets a fresh database: a temporary SQLite file, or PostgreSQL when
TEST_DATABASE_URL is set (its tables are dropped and recreated for each test)."""
import os
import sys

import pytest

APP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP_DIR)

from linux_quiz import create_app  # noqa: E402
from linux_quiz.extensions import db  # noqa: E402

ENV_VARS = (
    "DATABASE_URL", "REQUIRE_DATABASE", "SECRET_KEY", "COOKIE_SECURE", "STREAK_TIMEZONE",
    "TRUST_CLOUDFLARE", "LOG_LEVEL", "LTQ_CONFIG", "LTQ_CONTENT_DIR",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Tests never inherit the developer's environment."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def database_url(tmp_path):
    return os.environ.get("TEST_DATABASE_URL") or "sqlite:///" + (tmp_path / "test.db").as_posix()


@pytest.fixture
def app(monkeypatch, database_url):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    application = create_app("testing")
    with application.app_context():
        db.drop_all()
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db_session(app):
    with app.app_context():
        yield db.session

