"""Days, weeks and months on the café's calendar (Singapore)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from restock.services.periods import (
    Span, buckets, local_day, month_to_date, period_span, same_days_last_month, same_days_last_week, utc_bounds,
    week_to_date,
)

TODAY = date(2026, 12, 19)  # a Saturday


def test_local_day_uses_singapore_midnight():
    assert local_day(datetime(2026, 12, 18, 15, 59, tzinfo=timezone.utc)) == date(2026, 12, 18)  # 23:59
    assert local_day(datetime(2026, 12, 18, 16, 0)) == TODAY  # 00:00; SQLite returns naive UTC


def test_utc_bounds():
    assert utc_bounds(Span(TODAY, TODAY)) == (
        datetime(2026, 12, 18, 16, tzinfo=timezone.utc), datetime(2026, 12, 19, 16, tzinfo=timezone.utc))


@pytest.mark.parametrize("today, week, last_week", [
    (date(2026, 12, 14), (14, 14), (7, 7)),  # Monday
    (date(2026, 12, 20), (14, 20), (7, 13)),  # Sunday
])
def test_weeks_start_on_monday(today, week, last_week):
    for span, days in ((week_to_date(today), week), (same_days_last_week(today), last_week)):
        assert span == Span(date(2026, 12, days[0]), date(2026, 12, days[1]))


@pytest.mark.parametrize("today, first, last", [
    (TODAY, date(2026, 11, 1), date(2026, 11, 19)),
    (date(2026, 12, 31), date(2026, 11, 1), date(2026, 11, 30)),
    (date(2027, 1, 5), date(2026, 12, 1), date(2026, 12, 5)),
    (date(2028, 3, 30), date(2028, 2, 1), date(2028, 2, 29)),
])
def test_same_days_last_month(today, first, last):
    assert month_to_date(today) == Span(today.replace(day=1), today)
    assert same_days_last_month(today) == Span(first, last)


@pytest.mark.parametrize("key, count", [("week", 7), ("month", 31), ("quarter", 13)])
def test_buckets_cover_the_period_without_gaps(key, count):
    made = buckets(key, TODAY)
    assert len(made) == count
    for before, after in zip(made, made[1:]):
        assert after.span.first == before.span.last + timedelta(days=1)
    assert made[0].span.first == period_span(key, TODAY).first
    assert period_span(key, TODAY).last == TODAY
    assert sum(TODAY in bucket.span for bucket in made) == 1


def test_bucket_labels():
    assert [b.label for b in buckets("week", TODAY)][:2] == ["Mon 14", "Tue 15"]
    assert [b.label for b in buckets("month", TODAY) if b.label] == ["1", "5", "10", "15", "20", "25", "30"]
    quarter = buckets("quarter", TODAY)
    assert [b.label for b in quarter][:4] == ["21 Sep", "", "", "12 Oct"]
    assert quarter[-1].name == "Week of 14 Dec"
    assert buckets("month", TODAY)[13].name == "14 Dec"
