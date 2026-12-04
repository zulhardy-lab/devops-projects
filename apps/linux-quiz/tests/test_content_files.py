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


def test_breakdown_not_exceeded():
    counts = Counter((q.category, q.difficulty) for q in CONTENT.questions)
    for (category, difficulty), count in counts.items():
        assert count <= TARGET_BREAKDOWN[category][difficulty], (category, difficulty, count)
