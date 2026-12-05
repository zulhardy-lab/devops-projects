"""Points for one attempt and how attempt statuses compare and count (spec §7.1, §7.2, §7.4)."""
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

BASE_POINTS = (150, 100, 75, 50)
REVEAL_POINTS = 25
DIFFICULTY_MULT = {"beginner": 1.0, "intermediate": 1.25, "advanced": 1.5}
MODE_MULT = {"study": 1.0, "incident": 1.5}

STATUS_ORDER = ("solved", "revealed", "failed", "skipped")
# timed_out is a failure that the server noticed rather than one the learner chose.
_STATUS_RANK = {status: position for position, status in enumerate(STATUS_ORDER)}
_STATUS_RANK["timed_out"] = _STATUS_RANK["failed"]

_COUNTS_AS = {
    "solved": "completed",
    "revealed": "failed",
    "failed": "failed",
    "timed_out": "failed",
    "skipped": "skipped",
}


def _round_half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), ROUND_HALF_UP))


def _scaled(base: int, difficulty: str, mode: str) -> int:
    # str() keeps the multipliers exact (1.25 rather than its binary approximation).
    multiplier = Decimal(str(DIFFICULTY_MULT[difficulty])) * Decimal(str(MODE_MULT[mode]))
    return _round_half_up(Decimal(base) * multiplier)


def attempt_points(status: str, hints_used: int, difficulty: str, mode: str) -> int:
    if status == "solved":
        if not 0 <= hints_used < len(BASE_POINTS):
            raise ValueError(f"hints_used must be 0-{len(BASE_POINTS) - 1}, got {hints_used}")
        return _scaled(BASE_POINTS[hints_used], difficulty, mode)
    if status == "revealed":
        # A shown answer pays a flat 25 whatever the difficulty (spec §7.3).
        return REVEAL_POINTS
    return 0


def score_delta(previous_best: int, new_points: int) -> int:
    return max(0, new_points - previous_best)


def better_status(a: str | None, b: str) -> str:
    """The better of the stored best status `a` and a new status `b`; a tie keeps `a`."""
    if a is None:
        return b
    return b if _STATUS_RANK[b] < _STATUS_RANK[a] else a


def counts_as(status: str) -> Literal["completed", "failed", "skipped"] | None:
    return _COUNTS_AS.get(status)


def max_points(difficulty: str, mode: str) -> int:
    return attempt_points("solved", 0, difficulty, mode)
