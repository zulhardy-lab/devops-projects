import uuid
from datetime import datetime

from linux_quiz.extensions import db
from linux_quiz.models import Attempt, Question, QuestionProgress, Submission, UserStats


def open_attempt(user_id: uuid.UUID, question_id: int, mode: str) -> Attempt | None:
    return (db.session.query(Attempt)
            .filter_by(user_id=user_id, question_id=question_id, mode=mode, status="open").one_or_none())


def stale_open_attempts(user_id: uuid.UUID, started_before: datetime) -> list[Attempt]:
    return (db.session.query(Attempt)
            .filter(Attempt.user_id == user_id, Attempt.status == "open", Attempt.started_at < started_before)
            .all())


def attempt_of(user_id: uuid.UUID, attempt_id: int) -> Attempt | None:
    attempt = db.session.get(Attempt, attempt_id)
    return attempt if attempt is not None and attempt.user_id == user_id else None


def question_progress(user_id: uuid.UUID, question_id: int) -> QuestionProgress | None:
    return db.session.query(QuestionProgress).filter_by(user_id=user_id, question_id=question_id).one_or_none()


def best_statuses(user_id: uuid.UUID) -> list[str]:
    return [row.best_status for row in db.session.query(QuestionProgress.best_status).filter_by(user_id=user_id)]


def stats_for_update(user_id: uuid.UUID) -> UserStats:
    """The user's stats row, locked for the rest of the transaction (two tabs finishing at once)."""
    return db.session.query(UserStats).filter_by(user_id=user_id).with_for_update().populate_existing().one()


def last_submission(attempt_id: int) -> Submission | None:
    return (db.session.query(Submission).filter_by(attempt_id=attempt_id)
            .order_by(Submission.id.desc()).first())


def solved_in_category(user_id: uuid.UUID, category_id: int) -> int:
    return (db.session.query(QuestionProgress)
            .join(Question, Question.id == QuestionProgress.question_id)
            .filter(QuestionProgress.user_id == user_id, QuestionProgress.best_status == "solved",
                    Question.category_id == category_id, Question.is_active.is_(True))
            .count())
