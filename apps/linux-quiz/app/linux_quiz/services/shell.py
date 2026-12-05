"""Values every page's shell shows: the header's streak and XP chips and the guest footer."""
from dataclasses import dataclass

from flask import current_app, g

from linux_quiz.extensions import db
from linux_quiz.models import UserStats
from linux_quiz.models._types import utcnow
from linux_quiz.services.streaks import DayStreak, current_day_streak, today_in


@dataclass(frozen=True)
class ShellInfo:
    day_streak: int
    total_score: int
    guest_label: str


def shell_info() -> ShellInfo:
    visitor = g.get("visitor")
    user = visitor.user if visitor else None
    if user is None:
        return ShellInfo(day_streak=0, total_score=0, guest_label="not saved yet")
    stats = db.session.get(UserStats, user.id)
    today = today_in(current_app.config["STREAK_TIMEZONE"], utcnow())
    streak = 0
    if stats is not None:
        streak = current_day_streak(
            DayStreak(current=stats.day_streak, longest=stats.longest_day_streak, last_day=stats.last_active_day),
            today)
    hex_id = user.id.hex
    return ShellInfo(day_streak=streak, total_score=stats.total_score if stats else 0,
                     guest_label=f"id {hex_id[:4]}…{hex_id[-4:]}")
