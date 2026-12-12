from sqlalchemy.exc import OperationalError

from restock.extensions import db


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}


def test_readyz_ok(client):
    assert client.get("/readyz").status_code == 200


def test_readyz_503_when_database_fails(client, monkeypatch):
    def broken(*args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("down"))

    monkeypatch.setattr(db.session, "execute", broken)
    assert client.get("/readyz").status_code == 503


def test_security_headers(client):
    assert "frame-ancestors 'none'" in client.get("/healthz").headers["Content-Security-Policy"]
