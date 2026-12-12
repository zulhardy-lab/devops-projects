"""Configuration classes. Values that differ per deployment come from environment variables."""
import logging
import os
from datetime import timedelta

log = logging.getLogger(__name__)

DISPLAY_TIMEZONE = "Asia/Singapore"  # the café's local time: shown on pages and used for PO-number years
MIN_CHECK_INTERVAL_SECONDS = 10  # anything shorter would keep the check in a tight loop


def env_flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _check_interval() -> int:
    explicit = os.environ.get("CHECK_INTERVAL_SECONDS")
    if explicit:
        seconds = int(explicit)
        if seconds < MIN_CHECK_INTERVAL_SECONDS:
            log.warning("CHECK_INTERVAL_SECONDS=%s is below the minimum; using %s", seconds, MIN_CHECK_INTERVAL_SECONDS)
            return MIN_CHECK_INTERVAL_SECONDS
        return seconds
    return 900 if os.environ.get("RESTOCK_ENV") == "prd" else 60


class BaseConfig:
    TESTING = False
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = None  # tokens live as long as the session cookie
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = "memory://"
    RATELIMIT_HEADERS_ENABLED = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    @classmethod
    def from_env(cls) -> dict:
        """The settings read from the environment at app creation time."""
        return {
            "DATABASE_URL": os.environ.get("DATABASE_URL") or None,
            "REQUIRE_DATABASE": env_flag("REQUIRE_DATABASE"),
            "SECRET_KEY_FROM_ENV": os.environ.get("SECRET_KEY") or None,
            "MANAGER_PASSWORD": os.environ.get("MANAGER_PASSWORD") or None,
            "SMTP_HOST": os.environ.get("SMTP_HOST") or "localhost",
            "SMTP_PORT": int(os.environ.get("SMTP_PORT") or 1025),
            "RUN_CHECKER": env_flag("RUN_CHECKER"),
            "RESTOCK_ENV": os.environ.get("RESTOCK_ENV") or None,
            "CHECK_INTERVAL_SECONDS": _check_interval(),
            "DISPLAY_TIMEZONE": DISPLAY_TIMEZONE,
            "CURRENCY_PREFIX": "S$",
            "COOKIE_SECURE": env_flag("COOKIE_SECURE"),
            "SESSION_COOKIE_SECURE": env_flag("COOKIE_SECURE"),  # the session cookie holds the CSRF token
            "TRUST_CLOUDFLARE": env_flag("TRUST_CLOUDFLARE"),
            "LOG_LEVEL": (os.environ.get("LOG_LEVEL") or "INFO").upper(),
        }


class DevelopmentConfig(BaseConfig):
    pass


class TestingConfig(BaseConfig):
    TESTING = True
    WTF_CSRF_ENABLED = False  # tests that check CSRF switch it back on
    RATELIMIT_ENABLED = False  # tests that check limits switch it back on


class ProductionConfig(BaseConfig):
    pass


_CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(name: str) -> type[BaseConfig]:
    try:
        return _CONFIGS[name]
    except KeyError:
        raise ValueError(f"unknown configuration {name!r}; use one of {sorted(_CONFIGS)}") from None
