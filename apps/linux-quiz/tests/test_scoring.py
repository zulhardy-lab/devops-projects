import pytest

from linux_quiz.services.scoring import (
    attempt_points,
    better_status,
    counts_as,
    max_points,
    score_delta,
)


@pytest.mark.parametrize(
    ("status", "hints_used", "difficulty", "mode", "expected"),
    [
        ("solved", 0, "beginner", "study", 150),
        ("solved", 1, "beginner", "study", 100),
        ("solved", 2, "beginner", "study", 75),
        ("solved", 3, "beginner", "study", 50),
        ("revealed", 0, "beginner", "study", 25),
        ("solved", 0, "intermediate", "study", 188),
        ("solved", 0, "intermediate", "incident", 281),
        ("solved", 0, "advanced", "incident", 338),
        ("solved", 0, "beginner", "incident", 225),
        ("failed", 0, "beginner", "study", 0),
        ("skipped", 0, "beginner", "study", 0),
        ("timed_out", 0, "advanced", "incident", 0),
        ("abandoned", 0, "beginner", "study", 0),
    ],
)
def test_points_table(status, hints_used, difficulty, mode, expected):
    assert attempt_points(status, hints_used, difficulty, mode) == expected


@pytest.mark.parametrize(("previous_best", "new_points", "expected"), [(75, 225, 150), (225, 75, 0), (0, 25, 25)])
def test_score_delta(previous_best, new_points, expected):
    assert score_delta(previous_best, new_points) == expected


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("solved", "completed"),
        ("revealed", "failed"),
        ("failed", "failed"),
        ("timed_out", "failed"),
        ("skipped", "skipped"),
        ("abandoned", None),
        ("open", None),
    ],
)
def test_counts_as(status, expected):
    assert counts_as(status) == expected


@pytest.mark.parametrize(
    ("current", "new", "expected"),
    [
        ("failed", "solved", "solved"),
        ("solved", "revealed", "solved"),
        ("skipped", "revealed", "revealed"),
        (None, "skipped", "skipped"),
    ],
)
def test_better_status(current, new, expected):
    assert better_status(current, new) == expected


def test_max_total_is_27000():
    question_counts = {"beginner": 40, "intermediate": 40, "advanced": 20}
    total = sum(count * max_points(difficulty, "incident") for difficulty, count in question_counts.items())
    assert total == 27_000


@pytest.mark.parametrize("difficulty", ["beginner", "intermediate", "advanced"])
def test_revealed_pays_flat_25(difficulty):
    assert attempt_points("revealed", 0, difficulty, "study") == 25
