"""Per-category and per-difficulty performance, and the summary every page shows (spec §7, plan Task 9)."""
import pytest

from helpers import give_progress, make_question, make_user
from linux_quiz.extensions import db
from linux_quiz.models import UserStats
from linux_quiz.services import progress


def perf(user, slug):
    return next(c for c in progress.category_performance(user) if c.slug == slug)


def test_mastery_caps_incident_points(app):
    with app.app_context():
        user = make_user()
        a, b = make_question(category="memory"), make_question(category="memory")
        give_progress(user, a, "solved", 225)  # incident pay counts as the study maximum, 150
        give_progress(user, b, "failed", 0)
        memory = perf(user, "memory")
        assert (memory.attempted, memory.solved, memory.failed) == (2, 1, 1)
        assert memory.mastery_pct == 50
        assert memory.xp == 225


def test_strong_weak_need_three_attempts(app):
    with app.app_context():
        user = make_user()
        qs = [make_question(category="memory") for _ in range(3)]
        weak = [make_question(category="disk") for _ in range(3)]
        give_progress(user, qs[0], "solved", 150)
        give_progress(user, qs[1], "solved", 150)
        assert perf(user, "memory").label == ""  # 100% but only 2 attempted
        give_progress(user, qs[2], "solved", 100)
        assert perf(user, "memory").label == "strong"
        for q in weak:
            give_progress(user, q, "revealed", 25)
        disk = perf(user, "disk")
        assert disk.label == "weak" and disk.mastery_pct == 17


def test_no_user_gets_zeros(app):
    with app.app_context():
        make_question(category="memory")
        rows = progress.category_performance(None)
        assert all(r.attempted == 0 and r.mastery_pct == 0 and r.label == "" for r in rows)
        summary = progress.summary(None)
        assert (summary.total_score, summary.completed, summary.rank.number) == (0, 0, 1)
        assert summary.next_rank.name == "Junior Sysadmin"


def test_difficulty_performance(app):
    with app.app_context():
        user = make_user()
        b1, b2 = make_question(difficulty="beginner"), make_question(difficulty="beginner")
        make_question(difficulty="advanced")
        give_progress(user, b1, "solved", 150)
        give_progress(user, b2, "failed", 0)
        rows = {r.difficulty: r for r in progress.difficulty_performance(user)}
        assert (rows["beginner"].solved, rows["beginner"].attempted, rows["beginner"].total) == (1, 2, 2)
        assert rows["beginner"].pct == 50
        assert (rows["advanced"].attempted, rows["advanced"].pct, rows["advanced"].total) == (0, 0, 1)
        assert rows["intermediate"].total == 0


@pytest.mark.parametrize(("score", "solved", "rank", "nxt"), [
    (4275, 38, "Senior Linux Engineer", "DevOps Engineer"),
    (9000, 60, "Principal Infrastructure Engineer", None),
])
def test_summary_rank(app, score, solved, rank, nxt):
    with app.app_context():
        user = make_user()
        stats = db.session.get(UserStats, user.id)
        stats.total_score, stats.completed = score, solved
        summary = progress.summary(user)
        assert summary.rank.name == rank
        assert (summary.next_rank.name if summary.next_rank else None) == nxt
