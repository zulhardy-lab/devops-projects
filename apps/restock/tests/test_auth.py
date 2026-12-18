from restock import create_app
from restock.extensions import db, limiter
from restock.models import AuditEntry


def _audit_actions():
    return [(e.actor, e.action) for e in db.session.query(AuditEntry).order_by(AuditEntry.id)]


def test_pages_redirect_to_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login?next=%2F"


def test_unknown_path_redirects_to_login(client):
    response = client.get("/no/such/page")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login?next=%2Fno%2Fsuch%2Fpage"


def test_public_endpoints_need_no_login(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/login").status_code == 200


def test_login_wrong_password(app, client):
    response = client.post("/login", data={"username": "manager", "password": "nope"})
    assert response.status_code == 200
    assert b"Wrong user name or password" in response.data
    with app.app_context():
        assert _audit_actions() == [("system", "login.failed")]
    assert client.get("/").status_code == 302


def test_login_right_password(app, client):
    response = client.post("/login", data={"username": "manager", "password": "test-manager-pw"})
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    with app.app_context():
        assert _audit_actions() == [("manager", "login.ok")]
    assert not client.get("/").headers.get("Location", "").startswith("/login")


def test_login_without_configured_password(monkeypatch, database_url):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    application = create_app("testing")
    with application.app_context():
        db.create_all()
    client = application.test_client()
    response = client.post("/login", data={"username": "manager", "password": ""})
    assert response.status_code == 200
    assert b"not configured" in response.data
    assert client.get("/").status_code == 302
    with application.app_context():
        db.drop_all()


def _login_with_next(client, next_value):
    return client.post("/login?next=" + next_value, data={"username": "manager", "password": "test-manager-pw"})


def test_login_next_never_leaves_the_site(client):
    bad = ("//evil.example/x", "https://evil.example", "%2F%5Cevil", "/%09/evil.example", "/%0a/evil.example",
           "/%0d/evil.example", "/a%5Cb", "%2F%2Fevil.example", "%2F%09%2Fevil.example")
    for value in bad:
        response = _login_with_next(client, value)
        assert response.status_code == 302
        assert response.headers["Location"] == "/", value
        client.post("/logout")
    response = _login_with_next(client, "/orders")
    assert response.headers["Location"] == "/orders"
    client.post("/logout")
    response = _login_with_next(client, "%2Forders%3Ftab%3Dsent")
    assert response.headers["Location"] == "/orders?tab=sent"


def test_head_and_options_are_not_served_without_login(client):
    for method in (client.head, client.options):
        response = method("/")
        assert response.status_code == 302
        assert response.headers["Location"].startswith("/login")
        assert b"Redirecting" in response.data or not response.data  # only the redirect notice, no page


def test_readyz_and_static_need_no_login(client):
    assert client.get("/readyz").status_code == 200
    response = client.get("/static/vendor/bootstrap/bootstrap.min.css")
    assert response.status_code == 200
    response.close()


def test_password_never_reaches_the_audit_log(app, client):
    client.post("/login", data={"username": "manager", "password": "wrong-secret-pw"})
    client.post("/login", data={"username": "manager", "password": "test-manager-pw"})
    with app.app_context():
        rows = db.session.query(AuditEntry).all()
        assert len(rows) == 2
        for row in rows:
            text = f"{row.actor} {row.action} {row.target} {row.details}"
            assert "wrong-secret-pw" not in text and "test-manager-pw" not in text


def test_next_survives_a_failed_login(client):
    response = client.post("/login?next=%2Forders", data={"username": "manager", "password": "nope"})
    assert response.status_code == 200
    assert b'name="next" value="/orders"' in response.data
    response = client.post("/login", data={"username": "manager", "password": "test-manager-pw", "next": "/orders"})
    assert response.headers["Location"] == "/orders"


def test_query_string_is_kept_in_next(client):
    response = client.get("/does-not-exist?x=1")
    assert response.headers["Location"] == "/login?next=%2Fdoes-not-exist%3Fx%3D1"


def test_public_endpoints_do_not_touch_the_database(app, client, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("database used")

    monkeypatch.setattr(db.session, "execute", boom)
    monkeypatch.setattr(db.session, "scalar", boom, raising=False)
    monkeypatch.setattr(db.session, "scalars", boom, raising=False)
    assert client.get("/healthz").status_code == 200
    response = client.get("/static/vendor/bootstrap/bootstrap.min.css")
    assert response.status_code == 200
    response.close()


def test_login_rate_limited(app, client):
    app.config["RATELIMIT_ENABLED"] = True
    limiter.init_app(app)  # the testing config leaves it off, so nothing is wired up yet
    limiter.reset()
    codes = [client.post("/login", data={"username": "manager", "password": "x"}).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    limiter.reset()


def test_logout(logged_in):
    assert logged_in.post("/logout").status_code == 302
    assert logged_in.get("/").headers["Location"].startswith("/login")


def _flashes(client):
    with client.session_transaction() as sess:
        return [(category, message) for category, message in sess.get("_flashes", [])]


def test_csrf_enforced_on_login(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    response = client.post("/login", data={"username": "manager", "password": "test-manager-pw"})
    assert response.status_code == 302 and response.headers["Location"] == "/login"
    assert client.get("/").headers["Location"].startswith("/login")  # not signed in


def test_expired_session_post_goes_to_login(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    response = client.post("/demo/simulate", data={"csrf_token": "from-an-old-session"})
    assert response.status_code == 302 and response.headers["Location"] == "/login"
    assert ("warning", "Your session expired; please sign in again.") in _flashes(client)


def test_expired_form_while_signed_in_goes_back(app, logged_in):
    app.config["WTF_CSRF_ENABLED"] = True
    response = logged_in.post("/stock/change", data={}, headers={"Referer": "http://localhost/stock/change?product=3"})
    assert response.status_code == 302 and response.headers["Location"] == "/stock/change?product=3"
    assert ("warning", "The form expired; please try again.") in _flashes(logged_in)
    for referer in ("https://evil.example/x", "http://evil.example/stock", "//evil.example/x", None):
        headers = {"Referer": referer} if referer else {}
        response = logged_in.post("/demo/simulate", data={}, headers=headers)
        assert response.headers["Location"] == "/", referer


def test_login_page_is_branded(app, client):
    app.config["WTF_CSRF_ENABLED"] = True  # the testing config turns it off
    html = client.get("/login").get_data(as_text=True)
    assert "Stock that reorders itself." in html
    assert 'class="login-brand"' in html
    assert 'name="csrf_token"' in html
    assert '<label for="username"' in html and '<label for="password"' in html
    assert ">Sign in</button>" in html
    assert "never to real suppliers" in html
