import pytest

from restock import create_app


def test_refuses_to_start_without_database_when_required(monkeypatch):
    monkeypatch.setenv("REQUIRE_DATABASE", "true")
    monkeypatch.setenv("MANAGER_PASSWORD", "x")
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app("testing")


def test_refuses_to_start_without_manager_password_when_required(monkeypatch, database_url):
    monkeypatch.setenv("REQUIRE_DATABASE", "true")
    monkeypatch.setenv("DATABASE_URL", database_url)
    with pytest.raises(RuntimeError, match="MANAGER_PASSWORD"):
        create_app("testing")


def test_starts_without_database_or_password():
    app = create_app("testing")
    assert app.config["RESTOCK_EPHEMERAL_DB"] is True
    assert app.config["MANAGER_PASSWORD"] is None


@pytest.mark.parametrize(
    "env,explicit,expected",
    [("uat", None, 60), ("prd", None, 900), (None, None, 60), ("prd", "30", 30), ("prd", "10", 10),
     ("prd", "5", 10), (None, "0", 10), (None, "-3", 10)],
)
def test_check_interval(monkeypatch, env, explicit, expected):
    if env:
        monkeypatch.setenv("RESTOCK_ENV", env)
    if explicit:
        monkeypatch.setenv("CHECK_INTERVAL_SECONDS", explicit)
    assert create_app("testing").config["CHECK_INTERVAL_SECONDS"] == expected


def test_check_interval_floor_is_logged(monkeypatch, caplog):
    monkeypatch.setenv("CHECK_INTERVAL_SECONDS", "0")
    with caplog.at_level("WARNING"):
        assert create_app("testing").config["CHECK_INTERVAL_SECONDS"] == 10
    assert any("CHECK_INTERVAL_SECONDS" in r.getMessage() for r in caplog.records)


def test_defaults(app):
    assert app.config["DISPLAY_TIMEZONE"] == "Asia/Singapore"
    assert app.config["CURRENCY_PREFIX"] == "S$"
    assert app.config["SMTP_HOST"] == "localhost" and app.config["SMTP_PORT"] == 1025
    assert app.config["PERMANENT_SESSION_LIFETIME"].total_seconds() == 8 * 3600
