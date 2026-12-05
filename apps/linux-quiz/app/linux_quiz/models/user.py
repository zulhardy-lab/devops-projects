import uuid
from datetime import datetime

from sqlalchemy import String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from linux_quiz.extensions import db
from linux_quiz.models._types import TZ, USER_KINDS, one_of, utcnow


class User(db.Model):
    """One person, guest or registered. Registering later updates this row, so progress stays attached."""

    __tablename__ = "users"
    __table_args__ = (one_of("kind", USER_KINDS, "ck_users_kind"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="guest")
    display_name: Mapped[str | None] = mapped_column(String(60))
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)
    registered_at: Mapped[datetime | None] = mapped_column(TZ)
