"""Feedback on a question: what gets saved, and what the sum, the trap field and the limits keep out."""
import re

import pytest

from helpers import make_question
from linux_quiz.extensions import db, limiter
from linux_quiz.models import Suggestion

SLUG = "memory-slow-website"
JSON = {"Accept": "application/json"}


@pytest.fixture(autouse=True)
def questions(app):
    with app.app_context():
        make_question(slug=SLUG)
        make_question(slug="other-question")
        db.session.commit()


def open_page(client, slug=SLUG, mode="study"):
    """The attempt id and the answer to the sum shown on the page."""
    html = client.get(f"/play/{slug}?mode={mode}").get_data(as_text=True)
    attempt_id = re.search(r'name="attempt_id" value="(\d+)"', html)[1]
    a, b = re.search(r"What is (\d+) \+ (\d+)\?", html).groups()
    return {"attempt_id": attempt_id, "sum": str(int(a) + int(b)), "message": "Add a hint", "website": ""}


def send(client, fields, slug=SLUG, headers=JSON, **changes):
    return client.post(f"/play/{slug}/suggestion", data={**fields, **changes}, headers=headers)


def saved(app):
    with app.app_context():
        return [(s.mode, s.message) for s in db.session.query(Suggestion).order_by(Suggestion.id)]


@pytest.mark.parametrize("mode", ["study", "incident"])
def test_saved_with_the_attempts_mode(app, client, mode):
    response = send(client, open_page(client, mode=mode))
    assert response.status_code == 200 and response.get_json() == {"sent": True}
    assert saved(app) == [(mode, "Add a hint")]


@pytest.mark.parametrize("changes", [
    {"sum": "0"}, {"sum": ""}, {"sum": "abc"}, {"sum": "１" * 5}, {"message": "   "}, {"message": "x" * 1001},
])
def test_rejected_with_a_new_sum(app, client, changes):
    response = send(client, open_page(client), **changes)
    assert response.status_code == 422
    assert response.get_json()["error"] and "What is" in response.get_json()["sum_question"]
    assert saved(app) == []


def test_filled_trap_looks_sent_but_saves_nothing(app, client):
    response = send(client, open_page(client), website="http://spam.example")
    assert response.get_json() == {"sent": True}
    assert saved(app) == []


def test_a_sum_works_once(app, client):
    fields = open_page(client)
    send(client, fields)
    assert send(client, fields).status_code == 422
    assert len(saved(app)) == 1


def test_no_page_view_no_save(app, client):
    assert send(client, {"attempt_id": "1", "sum": "4", "message": "spam"}).status_code == 404
    assert saved(app) == []


def test_another_questions_tab_keeps_this_sum(app, client):
    fields = open_page(client)
    open_page(client, slug="other-question")
    assert send(client, fields).status_code == 200


def test_crlf_and_nul_are_cleaned(app, client):
    message = "x\r\n" * 499 + "y\x00"
    assert send(client, open_page(client), message=message).status_code == 200
    assert saved(app)[0][1] == "x\n" * 499 + "y"


def test_without_javascript_redirects_to_the_same_attempt(app, client):
    fields = open_page(client)
    response = send(client, fields, headers={})
    assert response.status_code == 303
    assert f"attempt={fields['attempt_id']}" in response.location
    assert "Thanks, your feedback was sent." in client.get(response.location).get_data(as_text=True)


def test_without_javascript_an_error_keeps_the_text_escaped(app, client):
    response = send(client, open_page(client), headers={}, sum="0", message="<b>keep me</b>")
    html = response.get_data(as_text=True)
    assert response.status_code == 422
    assert "&lt;b&gt;keep me&lt;/b&gt;" in html and "<b>keep me</b>" not in html
    assert "That sum is not right" in html


def test_five_saved_per_hour_and_failures_do_not_count(app, client):
    app.config["RATELIMIT_ENABLED"] = True
    limiter.init_app(app)  # the testing config leaves it off, so nothing is wired up yet
    limiter.reset()
    assert send(client, open_page(client), sum="0").status_code == 422
    for _ in range(5):
        assert send(client, open_page(client)).status_code == 200
    assert send(client, open_page(client)).status_code == 429
    assert len(saved(app)) == 5
    limiter.reset()
