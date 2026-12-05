"""Checks over the real question files in app/content (spec §8.2, §13)."""
from collections import Counter
from pathlib import Path

import pytest

from linux_quiz.services.answer_matcher import match
from linux_quiz.services.content_loader import TARGET_BREAKDOWN, load_all

CONTENT_DIR = Path(__file__).resolve().parent.parent / "app" / "content"
CONTENT = load_all(CONTENT_DIR)  # a broken file fails collection, naming the file and field
ALIASES = [a.to_alias() for a in CONTENT.aliases]


def test_categories_are_the_eleven_of_the_spec():
    assert [c.slug for c in CONTENT.categories] == list(TARGET_BREAKDOWN)


def test_slugs_unique():
    slugs = [q.slug for q in CONTENT.questions]
    assert len(slugs) == len(set(slugs))


@pytest.mark.parametrize("spec", CONTENT.questions, ids=lambda q: q.slug)
def test_every_accepted_answer_matches_its_own_question(spec):
    answers = spec.answer_specs()
    for answer in answers:
        typed = answer.value if answer.kind == "exact" else answer.display
        result = match(typed, answers, ALIASES)
        assert result.matched is not None, f"{spec.slug}: {typed!r} is not accepted"


@pytest.mark.parametrize("spec", CONTENT.questions, ids=lambda q: q.slug)
def test_obviously_wrong_answers_are_rejected(spec):
    answers = spec.answer_specs()
    for typed in ("", "ls", "reboot", "help", "rm -rf /"):
        assert match(typed, answers, ALIASES).matched is None, f"{spec.slug} accepts {typed!r}"


def test_breakdown_exact():
    counts = Counter((q.category, q.difficulty) for q in CONTENT.questions)
    expected = {(c, d): n for c, by_difficulty in TARGET_BREAKDOWN.items() for d, n in by_difficulty.items() if n}
    assert dict(counts) == expected
    assert len(CONTENT.questions) == 100


NEAR_MISS_DIR = Path(__file__).resolve().parent / "near_misses"


def _near_misses() -> dict[str, list[str]]:
    import yaml

    merged: dict[str, list[str]] = {}
    for path in sorted(NEAR_MISS_DIR.glob("*.yaml")):
        for slug, answers in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).items():
            assert slug not in merged, f"{slug} listed twice in near_misses/"
            merged[slug] = answers
    return merged


NEAR_MISSES = _near_misses()


def test_every_question_has_near_misses():
    slugs = {q.slug for q in CONTENT.questions}
    assert set(NEAR_MISSES) == slugs, {"missing": slugs - set(NEAR_MISSES), "unknown": set(NEAR_MISSES) - slugs}
    for slug, answers in NEAR_MISSES.items():
        assert 3 <= len(answers) <= 6, slug


@pytest.mark.parametrize("spec", CONTENT.questions, ids=lambda q: q.slug)
def test_near_misses_rejected(spec):
    answers = spec.answer_specs()
    for typed in NEAR_MISSES.get(spec.slug, []):
        assert match(typed, answers, ALIASES).matched is None, f"{spec.slug} accepts near miss {typed!r}"


# ---- slow regexes (ReDoS) ---------------------------------------------------------------------------------
# Every answer is at most 200 characters, and each regex runs on every submission. A regex with nested
# repetition can take seconds on a crafted 200-character answer, so every content regex gets a time budget on
# inputs built to trigger backtracking.

REGEX_BUDGET_S = 0.05


# Grow step by step, finely at first: exponential backtracking doubles per extra character, so it crosses the
# budget within a few characters and is caught long before it could hang the test run.
_LENGTHS = tuple(range(10, 61, 2)) + (80, 100, 120, 140, 160, 180, 200)
_SEEDS = ("a", "1", "-", " ", "/", ".", "-a ", "a ", "'", '"', "x=", "a,", "\\")


def _adversarial_inputs(display: str, length: int) -> list[str]:
    inputs = []
    for seed in _SEEDS + (display.lower(), display.lower() + " "):
        body = (seed * (length // len(seed) + 1))[:length - 1]
        inputs += [body + "!", (display.lower() + " " + body)[:length - 1] + "!"]
    return inputs


def _slowest_match_s(pattern: str, display: str) -> float:
    """The slowest fullmatch over the adversarial inputs; stops at the first length that exceeds the budget."""
    import re
    import time

    compiled = re.compile(pattern)
    worst = 0.0
    for length in _LENGTHS:
        for text in _adversarial_inputs(display, length):
            start = time.perf_counter()
            compiled.fullmatch(text)
            worst = max(worst, time.perf_counter() - start)
            if worst > REGEX_BUDGET_S:
                return worst
    return worst


def test_timing_guard_catches_a_catastrophic_regex():
    assert _slowest_match_s(r"^(a+)+$", "aaa") > REGEX_BUDGET_S


@pytest.mark.parametrize("spec", CONTENT.questions, ids=lambda q: q.slug)
def test_regexes_are_fast_on_adversarial_input(spec):
    for answer in spec.accepted:
        if answer.kind == "regex":
            worst = _slowest_match_s(answer.value, answer.display)
            assert worst <= REGEX_BUDGET_S, f"{spec.slug}: {answer.value!r} took {worst * 1000:.0f} ms"
