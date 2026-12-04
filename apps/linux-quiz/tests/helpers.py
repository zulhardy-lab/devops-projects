"""Small builders for test data."""
from datetime import datetime, timezone

from linux_quiz.extensions import db
from linux_quiz.models import AcceptedAnswer, Category, Question, User, UserStats
from linux_quiz.services.identity import hash_token

_counter = {"n": 0}


def _next() -> int:
    _counter["n"] += 1
    return _counter["n"]


def make_user(kind: str = "guest", token: str | None = None) -> User:
    user = User(token_hash=hash_token(token or f"token-{_next()}"), kind=kind)
    db.session.add(user)
    db.session.flush()
    db.session.add(UserStats(user_id=user.id))
    db.session.flush()
    return user


def make_category(slug: str = "memory", name: str = "Memory", sort_order: int = 0) -> Category:
    category = db.session.query(Category).filter_by(slug=slug).one_or_none()
    if category is None:
        category = Category(slug=slug, name=name, sort_order=sort_order, description="")
        db.session.add(category)
        db.session.flush()
    return category


def make_question(slug: str | None = None, difficulty: str = "beginner", category: str = "memory",
                  answers: tuple[str, ...] = ("free -h",), time_limit: int = 600) -> Question:
    now = datetime.now(timezone.utc)
    question = Question(
        slug=slug or f"q-{_next()}", title="Title", incident_md="<p>Incident</p>", prompt="What first?",
        category=make_category(category), difficulty=difficulty, hint_1="h1", hint_2="h2", hint_3="h3",
        explanation_md="<p>Because.</p>", follow_up=["More"], severity="SEV-3",
        environment={"host": "web-01"}, incident_time_limit_s=time_limit, content_hash="0" * 64,
        is_active=True, created_at=now, updated_at=now,
    )
    db.session.add(question)
    db.session.flush()
    for i, value in enumerate(answers):
        db.session.add(AcceptedAnswer(question_id=question.id, kind="exact", value=value, display=value,
                                      sort_order=i))
    db.session.flush()
    return question
