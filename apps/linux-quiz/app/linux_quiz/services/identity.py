"""Guest identity: an opaque random token in a cookie; the database keeps only its SHA-256."""
import hashlib


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
