"""Jinja filters: money as S$1,234.50 and times in the display time zone."""
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from flask import Flask

from restock.services.mailer import format_money


def register(app: Flask) -> None:
    zone = ZoneInfo(app.config["DISPLAY_TIMEZONE"])

    def money(amount: Decimal) -> str:
        return format_money(amount)

    def localtime(value: datetime | str | None) -> str:
        """An aware UTC datetime (naive counts as UTC, as SQLite returns it) or its ISO text, as '12 Dec 2026, 14:05'."""
        if value is None or value == "":
            return "\u2014"
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        local = value.astimezone(zone)
        return f"{local.day} {local:%b %Y}, {local:%H:%M}"

    def days_bar(left: float | None) -> int:
        """Width step 0-10 of the days-left bar: 7 days or more is a full bar."""
        if left is None:
            return 0
        return max(0, min(10, round(left / 7 * 10)))

    app.add_template_filter(money, "money")
    app.add_template_filter(days_bar, "days_bar")
    app.add_template_filter(localtime, "localtime")
