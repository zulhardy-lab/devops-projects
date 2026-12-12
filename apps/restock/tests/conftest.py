"""Shared fixtures. Every test gets a fresh database: a temporary SQLite file, or PostgreSQL when
TEST_DATABASE_URL is set (its tables are dropped and recreated for each test)."""
import os
import sys

import pytest

APP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP_DIR)

from restock import create_app  # noqa: E402
from restock.extensions import db  # noqa: E402

ENV_VARS = (
    "DATABASE_URL", "REQUIRE_DATABASE", "SECRET_KEY", "MANAGER_PASSWORD", "SMTP_HOST", "SMTP_PORT",
    "RUN_CHECKER", "RESTOCK_ENV", "CHECK_INTERVAL_SECONDS", "COOKIE_SECURE", "TRUST_CLOUDFLARE",
    "LOG_LEVEL", "RESTOCK_CONFIG",
)


def pytest_configure(config):
    config.addinivalue_line("markers", "postgres: needs PostgreSQL; skipped unless TEST_DATABASE_URL is set")


def pytest_runtest_setup(item):
    if "postgres" in item.keywords and not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not set")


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
    monkeypatch.setenv("MANAGER_PASSWORD", "test-manager-pw")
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



@pytest.fixture
def logged_in(client):
    """The test client, signed in as the manager."""
    response = client.post("/login", data={"username": "manager", "password": "test-manager-pw"})
    assert response.status_code == 302
    return client
