"""Study Mode over HTTP: what the page reveals, the hint flow, CSRF, bad input, JSON and form posts."""
import re

import pytest

from helpers import make_question
from linux_quiz.extensions import db
from linux_quiz.models import Attempt, UserStats

HINTS = ("Look at the big picture first", "A classic one-word memory command", "Add the human-readable flag")
EXPLANATION = "Reading the available column tells the story"


@pytest.fixture
def question(app):
    with app.app_context():
        q = make_question(slug="memory-slow-website", answers=("free -h", "free -m"))
        q.hint_1, q.hint_2, q.hint_3 = HINTS
        q.explanation_md = f"<p>{EXPLANATION}</p>"
        db.session.commit()
        return q.slug


def form_fields(html: str) -> dict:
    fields = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', html))
    assert "attempt_id" in fields, "the question page carries its attempt id"
    return fields


def open_page(client, slug="memory-slow-website", mode="study"):
    response = client.get(f"/play/{slug}?mode={mode}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    return html, form_fields(html)


def post(client, slug, action, fields, json=True, **extra):
    headers = {"Accept": "application/json"} if json else {}
    return client.post(f"/play/{slug}/{action}", data={**fields, **extra}, headers=headers)


def test_get_has_no_hints_or_answers(client, question):
    html, _ = open_page(client)
    for secret in (*HINTS, EXPLANATION, "free -m"):
        assert secret not in html
    assert "root@web-01:~#" in html
    assert "Hint 1 of 3" in html


def test_hint_flow(client, question):
    _, fields = open_page(client)
    for n, text in enumerate(HINTS, start=1):
        response = post(client, question, "hint", fields)
        assert response.status_code == 200
        data = response.get_json()
        assert data["hint"] == text and data["status"] == "open"
        assert text in data["feedback_html"]
    assert post(client, question, "hint", fields).status_code == 409


def test_csrf_required(app, client, question):
    _, fields = open_page(client)
    fields.pop("csrf_token", None)
    app.config["WTF_CSRF_ENABLED"] = True
    response = client.post(f"/play/{question}/submit", data={**fields, "answer": "free -h"})
    assert response.status_code == 400


def test_csrf_token_accepted(app, client, question):
    app.config["WTF_CSRF_ENABLED"] = True
    html, fields = open_page(client)
    assert fields.get("csrf_token")
    response = post(client, question, "submit", fields, answer="free -h")
    assert response.status_code == 200 and response.get_json()["correct"] is True


def test_answer_too_long_400(client, question):
    _, fields = open_page(client)
    assert post(client, question, "submit", fields, answer="x" * 201).status_code == 400
    assert post(client, question, "submit", fields, json=False, answer="x" * 10240).status_code == 400


def test_empty_answer_is_not_a_wrong_submission(app, client, question):
    _, fields = open_page(client)
    response = post(client, question, "submit", fields, answer="   ")
    assert response.status_code == 422
    with app.app_context():
        assert db.session.get(Attempt, int(fields["attempt_id"])).wrong_submissions == 0


def test_unknown_slug_404(client, question):
    assert client.get("/play/no-such-question").status_code == 404
    assert client.post("/play/no-such-question/submit", data={"attempt_id": "1", "answer": "x"}).status_code == 404


def test_other_visitors_attempt_404(app, client, question):
    _, fields = open_page(client)
    stranger = app.test_client()
    assert post(stranger, question, "submit", fields, answer="free -h").status_code == 404


def test_wrong_answer_feedback(client, question):
    _, fields = open_page(client)
    data = post(client, question, "submit", fields, answer="uptime").get_json()
    assert data["correct"] is False and data["status"] == "open"
    assert "Not quite" in data["feedback_html"] and "uptime" in data["feedback_html"]


def test_submit_json_and_form(app, client, question):
    _, fields = open_page(client)
    data = post(client, question, "submit", fields, answer="Free  -H").get_json()
    assert (data["status"], data["correct"], data["points"]) == ("solved", True, 150)
    assert EXPLANATION in data["feedback_html"] and "free -m" in data["feedback_html"]

    other = app.test_client()
    _, fields2 = open_page(other)
    response = post(other, question, "submit", fields2, json=False, answer="free -h")
    assert response.status_code == 303
    page = other.get(response.headers["Location"]).get_data(as_text=True)
    assert EXPLANATION in page and "+150 XP" in page
    with app.app_context():
        totals = sorted(s.total_score for s in db.session.query(UserStats))
    assert totals == [150, 150]


def test_reveal_and_skip_routes(client, question):
    _, fields = open_page(client)
    data = post(client, question, "reveal", fields).get_json()
    assert (data["status"], data["points"]) == ("revealed", 25)
    assert "free -h" in data["feedback_html"]
    html, fields = open_page(client)
    assert post(client, question, "skip", fields).get_json()["status"] == "skipped"
