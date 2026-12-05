"""Guest identity: an opaque cookie token, a users row only on the first write (spec §6.1)."""
import hashlib

import pytest

from linux_quiz.extensions import db
from linux_quiz.models import User, UserStats
from linux_quiz.services.identity import COOKIE_NAME, TooManyNewVisitors, ensure_user


def _set_cookies(response) -> list[str]:
    return [h for h in response.headers.getlist("Set-Cookie") if h.startswith(f"{COOKIE_NAME}=")]


def test_first_visit_sets_cookie_no_row(client, app):
    response = client.get("/")
    assert response.status_code == 200
    (cookie,) = _set_cookies(response)
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Path=/" in cookie
    assert "Max-Age=34560000" in cookie
    assert "Secure" not in cookie
    token = cookie.split(";")[0].split("=", 1)[1]
    assert len(token) >= 43
    with app.app_context():
        assert db.session.query(User).count() == 0


def test_returning_visitor_keeps_cookie(client):
    client.get("/")
    first = client.get_cookie(COOKIE_NAME).value
    response = client.get("/")
    assert _set_cookies(response) == []
    assert client.get_cookie(COOKIE_NAME).value == first


def test_secure_flag(monkeypatch, database_url):
    from linux_quiz import create_app

    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    application = create_app("testing")
    with application.app_context():
        db.create_all()
    (cookie,) = _set_cookies(application.test_client().get("/"))
    assert "Secure" in cookie
    with application.app_context():
        db.drop_all()
        db.engine.dispose()


def _ensure_user_in_request(app, token: str | None = None, headers: dict | None = None,
                            ip: str = "10.0.0.1") -> User:
    all_headers = dict(headers or {})
    if token:
        all_headers["Cookie"] = f"{COOKIE_NAME}={token}"
    with app.test_request_context("/", headers=all_headers, environ_base={"REMOTE_ADDR": ip}):
        app.preprocess_request()
        user = ensure_user()
        return user.id


def test_ensure_user_creates_once(app):
    token = "a" * 43
    first = _ensure_user_in_request(app, token)
    second = _ensure_user_in_request(app, token)
    assert first == second
    with app.app_context():
        (user,) = db.session.query(User).all()
        assert user.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert user.kind == "guest"
        assert token not in repr([getattr(user, c.key) for c in User.__table__.columns])
        assert db.session.get(UserStats, user.id) is not None


def test_tampered_cookie_is_new_visitor(client):
    client.set_cookie(COOKIE_NAME, "garbage; <script>")
    response = client.get("/")
    assert response.status_code == 200
    (cookie,) = _set_cookies(response)
    assert "garbage" not in cookie


def test_synthetic_header(app):
    user_id = _ensure_user_in_request(app, "b" * 43, headers={"X-LTQ-Synthetic": "1"})
    with app.app_context():
        assert db.session.get(User, user_id).kind == "synthetic"


def test_new_visitor_limit(app):
    app.config["RATELIMIT_ENABLED"] = True
    for _ in range(20):
        _ensure_user_in_request(app)
    with pytest.raises(TooManyNewVisitors):
        _ensure_user_in_request(app)
    _ensure_user_in_request(app, ip="10.0.0.2")  # another address is not affected


def test_session_cookie_follows_cookie_secure(monkeypatch, database_url):
    """The session cookie carries the CSRF token: with COOKIE_SECURE it must be Secure too."""
    from linux_quiz import create_app

    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    assert create_app("testing").config["SESSION_COOKIE_SECURE"] is True
    monkeypatch.delenv("COOKIE_SECURE")
    assert create_app("testing").config["SESSION_COOKIE_SECURE"] is False
