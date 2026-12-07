from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from linux_quiz.extensions import db
from linux_quiz.models._types import MODES, TZ, one_of, utcnow

MESSAGE_MAX = 1000


class Suggestion(db.Model):
    """Feedback a learner sent about one question. Deliberately holds nothing about who sent it."""

    __tablename__ = "suggestions"
    __table_args__ = (one_of("mode", MODES, "ck_suggestions_mode"),)

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), nullable=False)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    message: Mapped[str] = mapped_column(String(MESSAGE_MAX), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)
