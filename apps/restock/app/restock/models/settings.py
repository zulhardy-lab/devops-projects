from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from restock.extensions import db


class AppSetting(db.Model):
    """Values every pod must share: the session-signing key, the last stock check's time and summary."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
