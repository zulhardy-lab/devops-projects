from linux_quiz import create_app
from linux_quiz.extensions import db
from linux_quiz.services.app_settings import get_or_create_secret_key


def test_secret_key_shared(db_session):
    first = get_or_create_secret_key()
    db_session.remove()
    second = get_or_create_secret_key()
    assert first == second
    assert len(first) >= 80


def test_app_uses_stored_key_without_env(monkeypatch, database_url):
    monkeypatch.setenv("DATABASE_URL", database_url)
    application = create_app("testing")
    with application.app_context():
        db.create_all()
    application.test_client().get("/questions")  # any page; health probes leave the key alone
    with application.app_context():
        assert application.config["SECRET_KEY"] == get_or_create_secret_key()
        db.drop_all()


def test_env_secret_key_wins(app):
    app.test_client().get("/healthz")
    assert app.config["SECRET_KEY"] == "test-only-key"
    with app.app_context():
        from linux_quiz.models import AppSetting
        assert db.session.get(AppSetting, "secret_key") is None


def _keyless_app(monkeypatch, database_url):
    """As in Kubernetes: a database, no SECRET_KEY in the environment, tables already migrated."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    application = create_app("testing")
    application.config["WTF_CSRF_ENABLED"] = True
    with application.app_context():
        db.create_all()
        from helpers import sync_real_content
        sync_real_content()
    return application


def test_first_request_to_a_fresh_worker_is_a_question_page(monkeypatch, database_url):
    application = _keyless_app(monkeypatch, database_url)
    try:
        response = application.test_client().get("/play/memory-slow-website?mode=study")
        assert response.status_code == 200
    finally:
        with application.app_context():
            db.drop_all()


def test_first_request_to_a_fresh_worker_is_a_post(monkeypatch, database_url):
    application = _keyless_app(monkeypatch, database_url)
    try:
        response = application.test_client().post("/play/memory-slow-website/submit", data={"answer": "free -h"})
        assert response.status_code == 400  # no CSRF token: a clean refusal, not a 500
    finally:
        with application.app_context():
            db.drop_all()


def test_health_probe_does_not_touch_the_secret_key(monkeypatch, database_url):
    application = _keyless_app(monkeypatch, database_url)
    try:
        assert application.test_client().get("/healthz").status_code == 200
        with application.app_context():
            from linux_quiz.models import AppSetting
            assert db.session.get(AppSetting, "secret_key") is None
    finally:
        with application.app_context():
            db.drop_all()
