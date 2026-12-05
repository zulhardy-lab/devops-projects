"""The play service: attempts, hints, submissions and what finishing an attempt does (spec §7)."""
from datetime import datetime, timedelta, timezone

import pytest

from helpers import make_question, make_user
from linux_quiz.extensions import db
from linux_quiz.models import Attempt, QuestionProgress, Submission, UserStats
from linux_quiz.services import play
from linux_quiz.services.answer_matcher import AnswerTooLong

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def ctx(app):
    with app.app_context():
        user = make_user()
        question = make_question(slug="memory-slow-website", answers=("free -h", "free -m"))
        db.session.commit()
        yield user, question


def stats(user) -> UserStats:
    db.session.expire_all()
    return db.session.get(UserStats, user.id)


def test_solve_no_hints_beginner(ctx):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    result = play.submit(attempt, "free -h", NOW)
    assert result.correct and result.points_awarded == 150
    assert attempt.status == "solved" and attempt.points == 150 and attempt.score_delta == 150
    s = stats(user)
    assert (s.total_score, s.completed, s.failed, s.skipped) == (150, 1, 0, 0)
    assert (s.day_streak, s.longest_day_streak, s.last_active_day) == (1, 1, NOW.date())
    assert (s.answer_streak, s.longest_answer_streak) == (1, 1)


def test_hints_reduce_points(ctx):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    assert play.request_hint(attempt) == "h1"
    assert play.request_hint(attempt) == "h2"
    assert play.submit(attempt, "free -m", NOW).points_awarded == 75


def test_third_hint_then_no_more(ctx):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    assert [play.request_hint(attempt) for _ in range(3)] == ["h1", "h2", "h3"]
    with pytest.raises(play.NoHintsLeft):
        play.request_hint(attempt)
    assert play.submit(attempt, "free -h", NOW).points_awarded == 50


def test_wrong_then_skip_is_failed(ctx):
    user, question = ctx
    first = play.start(user, question, "study", NOW)
    play.submit(first, "free -h", NOW)  # answer streak 1
    second_q = make_question(slug="disk-full")
    db.session.commit()
    attempt = play.start(user, second_q, "study", NOW)
    result = play.submit(attempt, "ls", NOW)
    assert not result.correct and attempt.status == "open" and attempt.wrong_submissions == 1
    play.skip(attempt, NOW)
    assert attempt.status == "failed" and attempt.points == 0
    s = stats(user)
    assert s.failed == 1 and s.answer_streak == 0 and s.longest_answer_streak == 1


def test_skip_without_submissions_is_skipped(ctx):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    play.skip(attempt, NOW)
    assert attempt.status == "skipped"
    s = stats(user)
    assert (s.completed, s.failed, s.skipped, s.total_score) == (0, 0, 1, 0)


def test_reveal_counts_as_failed_with_25(ctx):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    play.submit(attempt, "top", NOW)
    result = play.reveal(attempt, NOW)
    assert not result.correct and result.points_awarded == 25
    assert attempt.status == "revealed"
    s = stats(user)
    assert (s.total_score, s.failed, s.completed) == (25, 1, 0)


def test_best_score_rule(ctx):
    user, question = ctx
    study = play.start(user, question, "study", NOW)
    play.request_hint(study)
    play.request_hint(study)
    play.submit(study, "free -h", NOW)
    assert study.score_delta == 75
    incident = play.start(user, question, "incident", NOW)
    play.submit(incident, "free -h", NOW)
    assert incident.points == 225 and incident.score_delta == 150
    again = play.start(user, question, "study", NOW)
    play.request_hint(again)
    play.submit(again, "free -h", NOW)
    assert again.points == 100 and again.score_delta == 0
    s = stats(user)
    assert s.total_score == 225 and s.completed == 1
    progress = db.session.query(QuestionProgress).filter_by(user_id=user.id).one()
    assert (progress.best_points, progress.best_status) == (225, "solved")


def test_retry_failed_then_solve_moves_counts(ctx):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    play.submit(attempt, "ls", NOW)
    play.skip(attempt, NOW)
    assert stats(user).failed == 1
    retry = play.start(user, question, "study", NOW)
    assert retry.id != attempt.id
    play.submit(retry, "free -h", NOW)
    s = stats(user)
    assert (s.failed, s.completed) == (0, 1)


def test_double_submit_awards_once(ctx):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    play.submit(attempt, "free -h", NOW)
    again = play.submit(attempt, "free -h", NOW)
    assert again.correct and again.attempt.id == attempt.id
    assert stats(user).total_score == 150
    assert db.session.query(Submission).filter_by(attempt_id=attempt.id).count() == 1


def test_start_resumes_open_attempt(ctx):
    user, question = ctx
    first = play.start(user, question, "study", NOW)
    assert play.start(user, question, "study", NOW + timedelta(minutes=5)).id == first.id


@pytest.mark.parametrize("raw", ["", "   ", "$ ", "sudo "])
def test_empty_answer_not_recorded(ctx, raw):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    with pytest.raises(play.EmptyAnswer):
        play.submit(attempt, raw, NOW)
    assert attempt.wrong_submissions == 0
    assert db.session.query(Submission).count() == 0


def test_answer_too_long_not_recorded(ctx):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    with pytest.raises(AnswerTooLong):
        play.submit(attempt, "x" * 201, NOW)
    assert db.session.query(Submission).count() == 0


def test_abandoned_after_24h(ctx):
    user, question = ctx
    old = play.start(user, question, "study", NOW)
    play.request_hint(old)
    later = NOW + timedelta(hours=24, seconds=1)
    fresh = play.start(user, question, "study", later)
    db.session.refresh(old)
    assert old.status == "abandoned" and old.finished_at is not None
    assert fresh.id != old.id and fresh.hints_used == 0
    s = stats(user)
    assert (s.completed, s.failed, s.skipped, s.answer_streak) == (0, 0, 0, 0)
    assert db.session.query(QuestionProgress).count() == 0


def test_study_only_actions_refused_in_incident(ctx):
    user, question = ctx
    attempt = play.start(user, question, "incident", NOW)
    with pytest.raises(play.HintsNotAllowed):
        play.request_hint(attempt)
    with pytest.raises(play.NotAllowedInMode):
        play.reveal(attempt, NOW)
    with pytest.raises(play.NotAllowedInMode):
        play.skip(attempt, NOW)
    assert db.session.get(Attempt, attempt.id).status == "open"


def _closed_by_another_request(attempt, status="solved", points=150):
    """What a concurrent request has already committed, while this one still holds the attempt as open."""
    from sqlalchemy import update
    from sqlalchemy.orm.attributes import set_committed_value
    db.session.execute(update(Attempt).where(Attempt.id == attempt.id)
                       .values(status=status, points=points, score_delta=points, finished_at=NOW)
                       .execution_options(synchronize_session=False))
    db.session.commit()
    for name, value in (("status", "open"), ("points", 0), ("score_delta", 0), ("finished_at", None)):
        set_committed_value(attempt, name, value)  # as the second request read it, before the first committed
    assert attempt.status == "open"


@pytest.mark.parametrize("action", ["submit", "reveal", "skip"])
def test_concurrent_close_is_counted_once(ctx, action):
    user, question = ctx
    attempt = play.start(user, question, "study", NOW)
    _closed_by_another_request(attempt)
    if action == "submit":
        result = play.submit(attempt, "free -h", NOW)
    else:
        result = getattr(play, action)(attempt, NOW)
    assert (attempt.status, attempt.points, attempt.score_delta) == ("solved", 150, 150)
    assert result.correct and result.points_awarded == 150
    stats = db.session.get(UserStats, user.id)
    assert (stats.answer_streak, stats.total_score) == (0, 0)  # this request added nothing
    assert db.session.query(Submission).count() == 0
