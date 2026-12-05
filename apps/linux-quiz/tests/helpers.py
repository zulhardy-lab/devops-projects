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


def sync_real_content() -> None:
    """Load the real question files into the test database."""
    from pathlib import Path

    from linux_quiz.services.content_loader import load_all, sync

    sync(load_all(Path(__file__).resolve().parent.parent / "app" / "content"))


def give_progress(user: User, question: Question, best_status: str, best_points: int) -> None:
    """A best-result row, as if the user had finished the question."""
    from linux_quiz.models import QuestionProgress

    now = datetime.now(timezone.utc)
    db.session.add(QuestionProgress(user_id=user.id, question_id=question.id, best_status=best_status,
                                    best_points=best_points, last_attempted_at=now,
                                    first_completed_at=now if best_status == "solved" else None))
    db.session.flush()
