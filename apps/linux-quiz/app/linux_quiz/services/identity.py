"""Guest identity (spec §6.1): an opaque random token in a cookie; the database keeps only its SHA-256.

The users row is created on the visitor's first write (`ensure_user`), not on the first page view, so crawlers
and one-page visitors do not fill the table.
"""
import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from flask import Flask, current_app, g, request
from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter
from sqlalchemy.exc import IntegrityError

from linux_quiz.extensions import db
from linux_quiz.models import User
from linux_quiz.models._types import utcnow
from linux_quiz.repositories import user_repo
from linux_quiz.security import client_ip

COOKIE_NAME = "ltq_id"
COOKIE_MAX_AGE_S = 400 * 24 * 3600  # 34,560,000
COOKIE_REFRESH_AFTER = timedelta(days=1)
LAST_SEEN_EVERY = timedelta(hours=1)
NEW_VISITOR_LIMIT = parse("20/hour")
SYNTHETIC_HEADER = "X-LTQ-Synthetic"

# secrets.token_urlsafe(32) gives 43 URL-safe characters; anything else in the cookie is not ours.
_TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43,64}")


class TooManyNewVisitors(Exception):
    """More than 20 new users from one address within an hour."""


@dataclass
class Visitor:
    token: str
    user: User | None
    issue_cookie: bool


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# Static files and health probes need no identity (and must not mint cookies in parallel with the page).
_NO_IDENTITY_BLUEPRINTS = {"health"}


def load_visitor() -> Visitor | None:
    """Who is asking. A missing or malformed cookie gets a new token; a well-formed token with no users
    row yet is a visitor who has not saved anything, and keeps its token."""
    if request.endpoint == "static" or request.blueprint in _NO_IDENTITY_BLUEPRINTS:
        return None
    token = request.cookies.get(COOKIE_NAME, "")
    if not _TOKEN_FORMAT.fullmatch(token):
        visitor = Visitor(token=secrets.token_urlsafe(32), user=None, issue_cookie=True)
    else:
        user = user_repo.get_by_token_hash(hash_token(token))
        stale = user is not None and utcnow() - _aware(user.last_seen_at) > COOKIE_REFRESH_AFTER
        visitor = Visitor(token=token, user=user, issue_cookie=stale)
    g.visitor = visitor
    return visitor


def ensure_user() -> User:
    """The visitor's users row, created (with its stats row) on first use."""
    visitor: Visitor = g.visitor
    if visitor.user is not None:
        return visitor.user
    limiter: FixedWindowRateLimiter = current_app.extensions["ltq_new_visitor_limiter"]
    if current_app.config.get("RATELIMIT_ENABLED") and not limiter.hit(NEW_VISITOR_LIMIT, "new-visitor",
                                                                     client_ip()):
        raise TooManyNewVisitors()
    kind = "synthetic" if request.headers.get(SYNTHETIC_HEADER) == "1" else "guest"
    token_hash = hash_token(visitor.token)
    try:
        user = user_repo.add_with_stats(token_hash, kind)
        db.session.commit()
    except IntegrityError:
        # The same new cookie arrived on two requests at once: the other one created the row.
        db.session.rollback()
        user = user_repo.get_by_token_hash(token_hash)
        if user is None:
            raise
    visitor.user = user
    visitor.issue_cookie = True
    return user


def _aware(moment: datetime) -> datetime:
    # SQLite returns naive datetimes; they are stored in UTC.
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _before_request() -> None:
    load_visitor()  # a before_request hook that returns a value would replace the response


def _after_request(response):
    visitor: Visitor | None = g.get("visitor")
    if visitor is None:
        return response
    if visitor.issue_cookie:
        response.set_cookie(COOKIE_NAME, visitor.token, max_age=COOKIE_MAX_AGE_S, path="/", httponly=True,
                            samesite="Lax", secure=current_app.config["COOKIE_SECURE"])
    user = visitor.user
    if user is not None and utcnow() - _aware(user.last_seen_at) > LAST_SEEN_EVERY:
        user.last_seen_at = utcnow()
        db.session.commit()
    return response


def register(app: Flask) -> None:
    app.extensions["ltq_new_visitor_limiter"] = FixedWindowRateLimiter(MemoryStorage())
    app.before_request(_before_request)
    app.after_request(_after_request)
