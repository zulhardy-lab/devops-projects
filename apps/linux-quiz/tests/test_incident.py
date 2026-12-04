"""Incident Mode: a server-side deadline, no hints, escalation (spec §7.3)."""
import re
from datetime import datetime, timedelta, timezone

import pytest
import yaml

from helpers import make_question, make_user
from linux_quiz.extensions import db
from linux_quiz.models import Attempt, UserStats
from linux_quiz.services import play
from linux_quiz.services.content_loader import load_question_file

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def ctx(app):
    with app.app_context():
        user = make_user()
        question = make_question(slug="net-timeout", difficulty="intermediate", answers=("traceroute 10.20.4.15",),
                                 time_limit=900)
        db.session.commit()
        yield user, question


def test_incident_correct_pays_full(ctx):
    user, question = ctx
    attempt = play.start(user, question, "incident", NOW)
    assert attempt.deadline_at is not None
    result = play.submit(attempt, "traceroute 10.20.4.15", NOW + timedelta(minutes=3))
    assert result.correct and attempt.points == 281


def test_submit_after_deadline_times_out(ctx):
    user, question = ctx
    attempt = play.start(user, question, "incident", NOW)
    late = NOW + timedelta(seconds=900 + 1)
    result = play.submit(attempt, "traceroute 10.20.4.15", late)
    assert not result.correct
    assert attempt.status == "timed_out" and attempt.points == 0
    stats = db.session.get(UserStats, user.id)
    assert (stats.failed, stats.completed, stats.total_score) == (1, 0, 0)


def test_expire_if_due(ctx):
    user, question = ctx
    attempt = play.start(user, question, "incident", NOW)
    assert play.expire_if_due(attempt, NOW + timedelta(seconds=900)) is False
    assert play.expire_if_due(attempt, NOW + timedelta(seconds=901)) is True
    assert attempt.status == "timed_out"
    assert play.expire_if_due(attempt, NOW + timedelta(seconds=999)) is False  # already closed
    study = play.start(user, question, "study", NOW)
    assert play.expire_if_due(study, NOW + timedelta(days=1)) is False


def test_escalate_is_failed(ctx):
    user, question = ctx
    attempt = play.start(user, question, "incident", NOW)
    play.escalate(attempt, NOW + timedelta(seconds=30))
    assert attempt.status == "failed" and attempt.points == 0
    assert db.session.get(UserStats, user.id).failed == 1
    study = play.start(user, question, "study", NOW)
    with pytest.raises(play.NotAllowedInMode):
        play.escalate(study, NOW)


@pytest.mark.parametrize(("difficulty", "expected"), [("beginner", 600), ("intermediate", 900), ("advanced", 1200)])
def test_time_limit_defaults(tmp_path, difficulty, expected):
    data = {
        "slug": "x-q", "title": "T", "category": "memory", "difficulty": difficulty, "severity": "SEV-3",
        "environment": {}, "incident": "I", "prompt": "P", "accepted": [{"exact": "free -h"}],
        "hints": ["a", "b", "c"], "explanation": "E", "follow_up": [],
    }
    path = tmp_path / "x-q.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert load_question_file(path).time_limit == expected
    path.write_text(yaml.safe_dump({**data, "time_limit": 300}), encoding="utf-8")
    assert load_question_file(path).time_limit == 300


# ---- routes ---------------------------------------------------------------------------------------------

@pytest.fixture
def slug(app):
    with app.app_context():
        q = make_question(slug="net-timeout", difficulty="intermediate", answers=("traceroute 10.20.4.15",),
                          time_limit=900)
        db.session.commit()
        return q.slug


def _open(client, slug):
    html = client.get(f"/play/{slug}?mode=incident").get_data(as_text=True)
    fields = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', html))
    return html, fields


def test_incident_page(client, slug):
    html, _ = _open(client, slug)
    assert "Escalate (give up, 0 XP)" in html
    assert "data-deadline=" in html and "data-now=" in html
    assert "Hint 1 of 3" not in html and "Show answer" not in html
    assert "281 XP" in html  # payout for an intermediate incident
    assert "Simulated incident" in html


def test_incident_hint_forbidden_403(client, slug):
    _, fields = _open(client, slug)
    for action in ("hint", "reveal", "skip"):
        response = client.post(f"/play/{slug}/{action}", data=fields, headers={"Accept": "application/json"})
        assert response.status_code == 403, action


def test_incident_resumes_same_attempt(app, client, slug):
    _, first = _open(client, slug)
    _, second = _open(client, slug)
    assert first["attempt_id"] == second["attempt_id"]
    with app.app_context():
        assert db.session.query(Attempt).count() == 1


def test_reload_after_deadline_shows_timeout(app, client, slug):
    _, fields = _open(client, slug)
    with app.app_context():
        attempt = db.session.get(Attempt, int(fields["attempt_id"]))
        attempt.deadline_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.session.commit()
    html, again = _open(client, slug)
    assert "Time&#39;s up" in html or "Time's up" in html
    assert again["attempt_id"] == fields["attempt_id"]
    with app.app_context():
        assert db.session.get(Attempt, int(fields["attempt_id"])).status == "timed_out"


def test_submit_route_after_deadline(app, client, slug):
    _, fields = _open(client, slug)
    with app.app_context():
        attempt = db.session.get(Attempt, int(fields["attempt_id"]))
        attempt.deadline_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.session.commit()
    data = client.post(f"/play/{slug}/submit", data={**fields, "answer": "traceroute 10.20.4.15"},
                       headers={"Accept": "application/json"}).get_json()
    assert (data["status"], data["points"], data["correct"]) == ("timed_out", 0, False)


def test_escalate_route(client, slug):
    _, fields = _open(client, slug)
    data = client.post(f"/play/{slug}/escalate", data=fields, headers={"Accept": "application/json"}).get_json()
    assert (data["status"], data["points"]) == ("failed", 0)
    assert "traceroute 10.20.4.15" in data["feedback_html"]
