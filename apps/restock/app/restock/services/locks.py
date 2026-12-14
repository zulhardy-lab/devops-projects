"""PostgreSQL advisory locks that keep pods from doing the same work at once.

The locks are transaction-scoped: the commit or rollback that ends the work releases them.
Other databases (SQLite in CI, one worker) have no competing pods, so they always succeed."""
import time

from sqlalchemy import text

from restock.extensions import db

PREPARE_LOCK_ID = 7340001
CHECK_LOCK_ID = 7340002


def try_lock(lock_id: int) -> bool:
    if db.session.get_bind().dialect.name != "postgresql":
        return True
    return bool(db.session.execute(text("SELECT pg_try_advisory_xact_lock(:id)"), {"id": lock_id}).scalar())


def wait_lock(lock_id: int, timeout: float = 5.0, poll: float = 0.25) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        if try_lock(lock_id):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll)
