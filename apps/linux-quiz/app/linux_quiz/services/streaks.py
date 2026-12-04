"""Day and answer streaks (spec §7.6)."""
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class DayStreak:
    current: int
    longest: int
    last_day: date | None


@dataclass(frozen=True)
class AnswerStreak:
    current: int
    longest: int


_ANSWER_STREAK_RESETS = frozenset({"revealed", "failed", "timed_out", "skipped"})


def record_solve_day(s: DayStreak, today: date) -> DayStreak:
    # A day at or before last_day (a second solve today, or STREAK_TIMEZONE moved the date back)
    # must not count twice.
    if s.last_day is not None and today <= s.last_day:
        return s
    if s.last_day == today - timedelta(days=1):
        current = s.current + 1
    else:
        current = 1
    return DayStreak(current=current, longest=max(s.longest, current), last_day=today)


def current_day_streak(s: DayStreak, today: date) -> int:
    """The streak to display: the stored one is stale once a whole day has been missed."""
    if s.last_day is None or s.last_day < today - timedelta(days=1):
        return 0
    return s.current


def record_attempt_end(s: AnswerStreak, status: str) -> AnswerStreak:
    if status == "solved":
        current = s.current + 1
        return AnswerStreak(current=current, longest=max(s.longest, current))
    if status in _ANSWER_STREAK_RESETS:
        return replace(s, current=0)
    return s


def today_in(tz_name: str, now: datetime) -> date:
    return now.astimezone(ZoneInfo(tz_name)).date()
