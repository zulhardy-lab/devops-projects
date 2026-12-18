"""Days, weeks (from Monday) and months on the café's calendar, and the same days one week or month earlier.

The database stores UTC; a delivery at 00:30 in Singapore belongs to that Singapore day."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from restock.config import DISPLAY_TIMEZONE

PERIODS = ("week", "month", "quarter")  # quarter: this week and the 12 before it
ZONE = ZoneInfo(DISPLAY_TIMEZONE)


@dataclass(frozen=True)
class Span:
    """Days from first to last, both included."""

    first: date
    last: date

    def __contains__(self, day: date) -> bool:
        return self.first <= day <= self.last


@dataclass(frozen=True)
class Bucket:
    """One bar of the chart. The label is empty where the axis skips it; the name is always there."""

    span: Span
    label: str
    name: str


def local_day(value: datetime) -> date:
    """The Singapore day of a stored time. Naive means UTC, as SQLite returns it."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZONE).date()


def local_today() -> date:
    return datetime.now(ZONE).date()


def utc_bounds(span: Span) -> tuple[datetime, datetime]:
    """The span as UTC times: from the start of its first day up to, not including, the day after its last."""
    start = datetime.combine(span.first, time(), ZONE)
    end = datetime.combine(span.last + timedelta(days=1), time(), ZONE)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def week_to_date(today: date) -> Span:
    return Span(today - timedelta(days=today.weekday()), today)


def month_to_date(today: date) -> Span:
    return Span(today.replace(day=1), today)


def same_days_last_week(today: date) -> Span:
    week = week_to_date(today)
    return Span(week.first - timedelta(days=7), week.last - timedelta(days=7))


def same_days_last_month(today: date) -> Span:
    """The 1st to the same date last month, or to that month's last day when it is shorter."""
    month_end = today.replace(day=1) - timedelta(days=1)
    return Span(month_end.replace(day=1), month_end.replace(day=min(today.day, month_end.day)))


def period_span(key: str, today: date) -> Span:
    if key == "week":
        return week_to_date(today)
    if key == "month":
        return month_to_date(today)
    return Span(week_to_date(today).first - timedelta(weeks=12), today)


def day_month(day: date) -> str:
    return f"{day.day} {day:%b}"


def buckets(key: str, today: date) -> list[Bucket]:
    """The bars: 7 days, every day of the month, or 13 weeks. Days still to come are included, and empty."""
    first = period_span(key, today).first
    if key == "quarter":
        mondays = [first + timedelta(weeks=week) for week in range(13)]
        return [
            Bucket(Span(monday, monday + timedelta(days=6)), day_month(monday) if number % 3 == 0 else "",
                   f"Week of {day_month(monday)}")
            for number, monday in enumerate(mondays)
        ]
    count = 7 if key == "week" else monthrange(today.year, today.month)[1]
    made = []
    for day in (first + timedelta(days=number) for number in range(count)):
        if key == "week":
            label = f"{day:%a} {day.day}"
        else:
            label = str(day.day) if day.day == 1 or day.day % 5 == 0 else ""
        made.append(Bucket(Span(day, day), label, day_month(day)))
    return made
