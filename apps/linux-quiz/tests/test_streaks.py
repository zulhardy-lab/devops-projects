from datetime import date, datetime, timedelta, timezone

from linux_quiz.services.streaks import (
    AnswerStreak,
    DayStreak,
    current_day_streak,
    record_attempt_end,
    record_solve_day,
    today_in,
)


def test_day_streak():
    day = date(2026, 12, 4)
    streak = DayStreak(current=0, longest=0, last_day=None)

    streak = record_solve_day(streak, day)
    streak = record_solve_day(streak, day)
    assert streak.current == 1

    streak = record_solve_day(streak, day + timedelta(days=1))
    assert streak.current == 2

    streak = record_solve_day(streak, day + timedelta(days=3))
    assert (streak.current, streak.longest) == (1, 2)

    assert current_day_streak(streak, day + timedelta(days=5)) == 0


def test_today_in_timezone():
    now = datetime(2026, 12, 4, 23, 30, tzinfo=timezone.utc)
    assert today_in("UTC", now) == date(2026, 12, 4)
    assert today_in("Asia/Kuala_Lumpur", now) == date(2026, 12, 5)


def test_answer_streak():
    streak = AnswerStreak(current=0, longest=0)
    for status in ("solved", "solved", "revealed"):
        streak = record_attempt_end(streak, status)
    assert (streak.current, streak.longest) == (0, 2)


def test_abandoned_leaves_answer_streak_unchanged():
    streak = AnswerStreak(current=3, longest=5)
    assert record_attempt_end(streak, "abandoned") == streak
