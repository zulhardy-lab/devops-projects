from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from linux_quiz.extensions import db


class AppSetting(db.Model):
    """Values every pod must share, such as the session-signing key (no Kubernetes Secret is available)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
