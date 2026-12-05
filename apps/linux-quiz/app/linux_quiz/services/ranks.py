"""Ranks need both a score and a number of solved questions (spec §7.5)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Rank:
    number: int
    name: str
    min_score: int
    min_solved: int


RANKS: tuple[Rank, ...] = (
    Rank(1, "Help Desk Intern", 0, 0),
    Rank(2, "Junior Sysadmin", 400, 4),
    Rank(3, "Linux Administrator", 1_250, 10),
    Rank(4, "Senior Linux Engineer", 3_000, 25),
    Rank(5, "DevOps Engineer", 4_750, 35),
    Rank(6, "Site Reliability Engineer", 6_500, 45),
    Rank(7, "Principal Infrastructure Engineer", 8_250, 50),
)


def rank_for(score: int, solved: int) -> Rank:
    current = RANKS[0]
    for rank in RANKS:
        if score >= rank.min_score and solved >= rank.min_solved:
            current = rank
    return current


def next_rank(score: int, solved: int) -> Rank | None:
    number = rank_for(score, solved).number
    return RANKS[number] if number < len(RANKS) else None
