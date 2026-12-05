import pytest

from linux_quiz.services.ranks import next_rank, rank_for


@pytest.mark.parametrize(
    ("score", "solved", "expected_number"),
    [
        (4_275, 38, 4),
        (10_000, 3, 1),
        (400, 4, 2),
        (8_250, 50, 7),
    ],
)
def test_rank_needs_both(score, solved, expected_number):
    assert rank_for(score, solved).number == expected_number


def test_next_rank():
    assert next_rank(8_250, 50) is None
    assert next_rank(4_275, 38).number == 5
