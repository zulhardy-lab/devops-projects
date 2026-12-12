import secrets

from sqlalchemy.exc import IntegrityError

from restock.extensions import db
from restock.models import AppSetting

SECRET_KEY_SETTING = "secret_key"


def get_or_create_secret_key() -> str:
    """The session-signing key shared by every pod: the first pod to ask creates it, the rest read it."""
    existing = db.session.get(AppSetting, SECRET_KEY_SETTING)
    if existing is not None:
        return existing.value
    try:
        with db.session.begin_nested():
            db.session.add(AppSetting(key=SECRET_KEY_SETTING, value=secrets.token_urlsafe(64)))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()  # another pod won the race; use its key
    return db.session.get(AppSetting, SECRET_KEY_SETTING).value


def get_setting(key: str) -> str | None:
    row = db.session.get(AppSetting, key)
    return row.value if row is not None else None


def set_setting(key: str, value: str) -> None:
    """Stage a setting; the caller commits."""
    db.session.merge(AppSetting(key=key, value=value))
