"""A small sum that stops generic form-filling bots. The session cookie is readable by the visitor, so it holds
a keyed hash of the answer, never the answer."""
import hashlib
import hmac
import secrets

from flask import current_app, session

_SESSION_KEY = "sums"
_KEPT = 5  # sums for the most recently viewed questions, so another tab doesn't break this one


def _digest(slug: str, answer: str) -> str:
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"{slug}:{answer}".encode(), hashlib.sha256).hexdigest()


def new_sum(slug: str) -> str:
    a, b = secrets.randbelow(9) + 1, secrets.randbelow(9) + 1
    sums = dict(session.get(_SESSION_KEY, []))
    sums.pop(slug, None)
    sums[slug] = _digest(slug, str(a + b))
    # A list of pairs: the cookie serializer would sort a dict's keys and lose which is oldest.
    session[_SESSION_KEY] = list(sums.items())[-_KEPT:]
    return f"What is {a} + {b}?"


def check_sum(slug: str, answer: str) -> bool:
    """True once per sum: right or wrong, it is used up."""
    sums = dict(session.get(_SESSION_KEY, []))
    expected = sums.pop(slug, None)
    session[_SESSION_KEY] = list(sums.items())
    return expected is not None and hmac.compare_digest(expected, _digest(slug, answer.strip()))
