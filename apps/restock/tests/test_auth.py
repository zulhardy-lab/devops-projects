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


def test_login_next_never_leaves_the_site(client):
    for bad in ("//evil.example/x", "https://evil.example", "/\\evil"):
        response = client.post("/login?next=" + bad.replace("\\", "%5C"),
                               data={"username": "manager", "password": "test-manager-pw"})
        assert response.status_code == 302
        assert response.headers["Location"] == "/"
        client.post("/logout")
    response = client.post("/login?next=/orders", data={"username": "manager", "password": "test-manager-pw"})
    assert response.headers["Location"] == "/orders"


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


def test_csrf_enforced_on_login(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    response = client.post("/login", data={"username": "manager", "password": "test-manager-pw"})
    assert response.status_code == 400
