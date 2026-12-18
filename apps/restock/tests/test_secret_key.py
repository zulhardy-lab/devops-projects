from flask import request
from restock import create_app
from restock.extensions import db
from restock.models import AppSetting
from restock.services.app_settings import get_or_create_secret_key, get_setting, set_setting


def test_secret_key_shared(db_session):
    first = get_or_create_secret_key()
    db_session.remove()
    second = get_or_create_secret_key()
    assert first == second
    assert len(first) >= 80


def test_get_and_set_setting(db_session):
    assert get_setting("last_check_at") is None
    set_setting("last_check_at", "one")
    set_setting("last_check_at", "two")
    db_session.commit()
    assert get_setting("last_check_at") == "two"


def test_app_uses_stored_key_without_env(monkeypatch, database_url):
    monkeypatch.setenv("DATABASE_URL", database_url)
    application = create_app("testing")
    with application.app_context():
        db.create_all()
    with application.test_request_context("/"):
        application.session_interface.open_session(application, request)
    with application.app_context():
        assert application.config["SECRET_KEY"] == get_or_create_secret_key()
        db.session.remove()  # PostgreSQL: an open read blocks the DROP TABLE below
        db.drop_all()


def test_env_secret_key_wins(app):
    app.test_client().get("/healthz")
    assert app.config["SECRET_KEY"] == "test-only-key"
    with app.app_context():
        assert db.session.get(AppSetting, "secret_key") is None


def test_health_probe_does_not_touch_the_secret_key(monkeypatch, database_url):
    monkeypatch.setenv("DATABASE_URL", database_url)
    application = create_app("testing")
    with application.app_context():
        db.create_all()
    try:
        assert application.test_client().get("/healthz").status_code == 200
        with application.app_context():
            assert db.session.get(AppSetting, "secret_key") is None
    finally:
        with application.app_context():
            db.drop_all()


def test_ephemeral_app_is_ready_and_opens_sessions():
    application = create_app("testing")  # no DATABASE_URL: in-memory SQLite, tables created at start-up
    assert application.test_client().get("/readyz").status_code == 200
    with application.test_request_context("/"):
        application.session_interface.open_session(application, request)
    assert application.config["SECRET_KEY"]
