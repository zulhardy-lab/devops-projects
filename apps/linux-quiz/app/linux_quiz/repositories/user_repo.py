from linux_quiz.extensions import db
from linux_quiz.models import User, UserStats


def get_by_token_hash(token_hash: str) -> User | None:
    return db.session.query(User).filter_by(token_hash=token_hash).one_or_none()


def add_with_stats(token_hash: str, kind: str) -> User:
    """Add a user and its stats row to the session (the caller commits)."""
    user = User(token_hash=token_hash, kind=kind)
    db.session.add(user)
    db.session.flush()
    db.session.add(UserStats(user_id=user.id))
    return user
