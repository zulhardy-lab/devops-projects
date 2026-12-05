import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Index, Integer, SmallInteger, String, \
    UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from linux_quiz.extensions import db
from linux_quiz.models._types import ATTEMPT_STATUSES, MODES, TZ, one_of, utcnow

_OPEN = text("status = 'open'")


class Attempt(db.Model):
    """One run of one question by one user in one mode."""

    __tablename__ = "attempts"
    __table_args__ = (
        one_of("mode", MODES, "ck_attempts_mode"),
        one_of("status", ATTEMPT_STATUSES, "ck_attempts_status"),
        Index("ix_attempts_user_question", "user_id", "question_id"),
        Index("uq_attempt_open", "user_id", "question_id", "mode", unique=True,
              sqlite_where=_OPEN, postgresql_where=_OPEN),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), nullable=False)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="open")
    hints_used: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    wrong_submissions: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)
    deadline_at: Mapped[datetime | None] = mapped_column(TZ)
    finished_at: Mapped[datetime | None] = mapped_column(TZ)
    points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score_delta: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    question = relationship("Question")


class Submission(db.Model):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("attempts.id"), nullable=False, index=True)
    raw: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized: Mapped[str] = mapped_column(String(400), nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # SET NULL: an accepted answer removed from the content must not block the sync (spec section 8.3).
    matched_answer_id: Mapped[int | None] = mapped_column(ForeignKey("accepted_answers.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)


class QuestionProgress(db.Model):
    """A user's best result on one question, across all attempts and modes."""

    __tablename__ = "question_progress"
    __table_args__ = (UniqueConstraint("user_id", "question_id", name="uq_question_progress_user_question"),)

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), nullable=False)
    best_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    best_status: Mapped[str] = mapped_column(String(12), nullable=False)
    first_completed_at: Mapped[datetime | None] = mapped_column(TZ)
    last_attempted_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)


class UserStats(db.Model):
    """Running totals, updated in the same transaction as the attempt that changes them."""

    __tablename__ = "user_stats"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    total_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    day_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    longest_day_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_active_day: Mapped[date | None] = mapped_column(Date)
    answer_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    longest_answer_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
