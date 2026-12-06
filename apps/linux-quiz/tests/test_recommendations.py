"""What to play next, the learning path and the daily challenge (plan Task 9)."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from helpers import give_progress, make_user, sync_real_content
from linux_quiz.extensions import db
from linux_quiz.models import Category, DailyChallenge, Question
from linux_quiz.services import recommendations


def by_slug(slug: str) -> Question:
    return db.session.query(Question).filter_by(slug=slug).one()


def test_recommend_new_visitor(app):
    with app.app_context():
        sync_real_content()
        question = recommendations.recommend_next(None)
        assert question.category.slug == "logs" and question.difficulty == "beginner"


def test_recommend_weakest_category(app):
    with app.app_context():
        sync_real_content()
        user = make_user()
        logs = db.session.query(Question).join(Question.category).filter_by(slug="logs").all()
        services = db.session.query(Question).join(Question.category).filter_by(slug="services").all()
        for q in logs + services:
            give_progress(user, q, "solved", 150)
        assert recommendations.recommend_next(user).category.slug == "processes"


def test_recommend_retries_failed_when_nothing_new(app):
    with app.app_context():
        sync_real_content()
        user = make_user()
        for q in db.session.query(Question).all():
            if q.slug == "memory-slow-website":
                give_progress(user, q, "failed", 0)
            else:
                give_progress(user, q, "solved", 150)
        assert recommendations.recommend_next(user).slug == "memory-slow-website"


def test_recommend_does_not_repeat_while_unattempted_remain(app):
    """Failing or skipping every question must walk through the bank, not loop on an easy one already failed."""
    with app.app_context():
        sync_real_content()
        user = make_user()
        seen = []
        for _ in range(25):
            question = recommendations.recommend_next(user)
            assert question.slug not in seen, f"{question.slug} came back after {seen}"
            seen.append(question.slug)
            give_progress(user, question, "failed", 0)


def test_recommend_rotates_retries_when_all_attempted(app):
    """With every question tried and none solved, 'Next' must not serve the question just finished."""
    with app.app_context():
        sync_real_content()
        user = make_user()
        for q in db.session.query(Question).all():
            give_progress(user, q, "skipped", 0)
        rows = {q.id: p for p, q in recommendations.best_results(user)}
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for n, p in enumerate(rows.values()):
            p.last_attempted_at = base + timedelta(minutes=n)
        previous = None
        for step in range(len(rows)):
            question = recommendations.recommend_next(user)
            assert question.slug != previous
            previous = question.slug
            rows[question.id].last_attempted_at = base + timedelta(days=1, minutes=step)  # as if just skipped


def test_recommend_none_when_all_solved(app):
    with app.app_context():
        sync_real_content()
        user = make_user()
        for q in db.session.query(Question).all():
            give_progress(user, q, "solved", 150)
        assert recommendations.recommend_next(user) is None
        assert recommendations.learning_path(user) == []


def test_learning_path(app):
    with app.app_context():
        sync_real_content()
        user = make_user()
        give_progress(user, by_slug("logs-silent-worker"), "failed", 0)
        path = recommendations.learning_path(user, n=3)
        assert [step.category.slug for step in path] == ["logs", "services", "processes"]
        assert path[0].failed_to_retry == 1
        logs = db.session.query(Question).join(Category).filter(Category.slug == "logs").all()
        assert path[0].remaining_by_difficulty == dict(Counter(q.difficulty for q in logs))
        assert path[1].failed_to_retry == 0


def test_daily_challenge_stable(app):
    with app.app_context():
        sync_real_content()
        first = recommendations.daily_challenge(date(2026, 12, 4))
        db.session.remove()
    with app.app_context():
        again = recommendations.daily_challenge(date(2026, 12, 4))
        assert again.id == first.id
        assert db.session.query(DailyChallenge).count() == 1
        others = {recommendations.daily_challenge(date(2026, 12, d)).id for d in range(5, 20)}
        assert len(others) > 1
