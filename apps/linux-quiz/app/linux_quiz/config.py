"""Configuration classes. Values that differ per deployment come from environment variables (see README)."""
import os

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def env_flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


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

    @classmethod
    def from_env(cls) -> dict:
        """The settings read from the environment at app creation time."""
        return {
            "DATABASE_URL": os.environ.get("DATABASE_URL") or None,
            "REQUIRE_DATABASE": env_flag("REQUIRE_DATABASE"),
            "SECRET_KEY_FROM_ENV": os.environ.get("SECRET_KEY") or None,
            "COOKIE_SECURE": env_flag("COOKIE_SECURE"),
            "SESSION_COOKIE_SECURE": env_flag("COOKIE_SECURE"),  # the session cookie holds the CSRF token
            "STREAK_TIMEZONE": os.environ.get("STREAK_TIMEZONE") or "UTC",
            "TRUST_CLOUDFLARE": env_flag("TRUST_CLOUDFLARE"),
            "LOG_LEVEL": (os.environ.get("LOG_LEVEL") or "INFO").upper(),
            "LTQ_CONTENT_DIR": os.environ.get("LTQ_CONTENT_DIR") or os.path.join(APP_DIR, "content"),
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
