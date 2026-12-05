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
