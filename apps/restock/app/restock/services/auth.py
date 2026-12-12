import hmac

from flask import current_app, session

MANAGER_USERNAME = "manager"
PUBLIC_ENDPOINTS = {"health.healthz", "health.readyz", "auth.login", "static"}


def check_credentials(username: str, password: str) -> bool:
    expected = current_app.config.get("MANAGER_PASSWORD")
    if not expected:
        return False
    # Both comparisons always run, so the answer does not reveal which part was wrong.
    user_ok = hmac.compare_digest(username.encode("utf-8"), MANAGER_USERNAME.encode("utf-8"))
    password_ok = hmac.compare_digest(password.encode("utf-8"), expected.encode("utf-8"))
    return user_ok and password_ok


def login_user() -> None:
    session.clear()  # a fresh session on every sign-in
    session["manager"] = True
    session.permanent = True


def logout_user() -> None:
    session.clear()


def is_logged_in() -> bool:
    return bool(session.get("manager"))


def safe_next(target: str | None) -> str:
    """Only paths on this site: a leading `//` or `/\\` would be read by browsers as another host."""
    if target and target.startswith("/") and not target.startswith(("//", "/\\")):
        return target
    return "/"
