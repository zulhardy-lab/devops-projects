from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from linux_quiz.extensions import db
from linux_quiz.models._types import ANSWER_KINDS, DIFFICULTIES, SEVERITIES, TZ, one_of, utcnow


class Category(db.Model):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Question(db.Model):
    __tablename__ = "questions"
    __table_args__ = (
        one_of("difficulty", DIFFICULTIES, "ck_questions_difficulty"),
        one_of("severity", SEVERITIES, "ck_questions_severity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    incident_md: Mapped[str] = mapped_column(Text, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    hint_1: Mapped[str] = mapped_column(Text, nullable=False)
    hint_2: Mapped[str] = mapped_column(Text, nullable=False)
    hint_3: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_md: Mapped[str] = mapped_column(Text, nullable=False)
    follow_up: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="SEV-3")
    environment: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    incident_time_limit_s: Mapped[int] = mapped_column(Integer, nullable=False, default=600)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)

    category: Mapped[Category] = relationship()
    answers: Mapped[list["AcceptedAnswer"]] = relationship(
        order_by="AcceptedAnswer.sort_order", cascade="all, delete-orphan")

    def hints(self) -> list[str]:
        return [self.hint_1, self.hint_2, self.hint_3]


class AcceptedAnswer(db.Model):
    __tablename__ = "accepted_answers"
    __table_args__ = (one_of("kind", ANSWER_KINDS, "ck_accepted_answers_kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    display: Mapped[str] = mapped_column(Text, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CommandAlias(db.Model):
    __tablename__ = "command_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    replacement: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class DailyChallenge(db.Model):
    __tablename__ = "daily_challenges"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), nullable=False)
