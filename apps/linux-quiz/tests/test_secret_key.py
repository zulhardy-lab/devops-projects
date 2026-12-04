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
    application.test_client().get("/healthz")
    with application.app_context():
        assert application.config["SECRET_KEY"] == get_or_create_secret_key()
        db.drop_all()


def test_env_secret_key_wins(app):
    app.test_client().get("/healthz")
    assert app.config["SECRET_KEY"] == "test-only-key"
    with app.app_context():
        from linux_quiz.models import AppSetting
        assert db.session.get(AppSetting, "secret_key") is None
