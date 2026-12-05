"""The dashboard, question bank and progress pages, and the Study/Incident nav links (plan Task 9)."""
import pytest
from markupsafe import escape

from helpers import give_progress, make_user, sync_real_content
from linux_quiz.extensions import db
from linux_quiz.models import Category, Question, User, UserStats
from linux_quiz.services.identity import COOKIE_NAME

TOKEN = "t" * 43


@pytest.fixture
def content(app):
    """Load the real questions; returns the slug a new visitor is recommended first."""
    with app.app_context():
        sync_real_content()
        return (db.session.query(Question.slug).join(Category).filter(Question.difficulty == "beginner")
                .order_by(Category.sort_order, Question.slug).first()[0])


def signed_in(client, app, score=0, solved=0):
    with app.app_context():
        user = make_user(token=TOKEN)
        stats = db.session.get(UserStats, user.id)
        stats.total_score, stats.completed = score, solved
        db.session.commit()
    client.set_cookie(COOKIE_NAME, TOKEN)


def test_pages_render_for_new_visitor(app, client, content):
    for path in ("/", "/questions", "/progress"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert 'style="' not in response.get_data(as_text=True), path
    with app.app_context():
        assert db.session.query(User).count() == 0


def test_dashboard_shows_rank_and_next(app, client, content):
    signed_in(client, app, score=4275, solved=38)
    html = client.get("/").get_data(as_text=True)
    assert "Senior Linux Engineer" in html
    assert "DevOps Engineer" in html
    assert "4,275" in html


def test_dashboard_recommends_for_new_visitor(client, content):
    html = client.get("/").get_data(as_text=True)
    assert f"/play/{content}?mode=study" in html
    assert f"/play/{content}?mode=incident" in html
    assert "Daily challenge" in html
    assert "+50 XP" not in html  # the spec defines no daily bonus


def test_bank_lists_and_filters(app, client, content):
    html = client.get("/questions").get_data(as_text=True)
    with app.app_context():
        titles = [q.title for q in db.session.query(Question)]
    assert all(str(escape(t)) in html for t in titles)

    signed_in(client, app)
    with app.app_context():
        user = db.session.query(User).one()
        memory = db.session.query(Question).filter_by(slug="memory-slow-website").one()
        give_progress(user, memory, "solved", 150)
        db.session.commit()
    html = client.get("/questions?category=memory&status=solved").get_data(as_text=True)
    assert "The website is extremely slow" in html
    assert "/play/memory-slow-website?mode=study" in html
    assert "/play/disk-no-space-left" not in html
    html = client.get("/questions?category=memory&status=new").get_data(as_text=True)
    assert "/play/memory-slow-website" not in html
    html = client.get("/questions?category=disk&status=solved").get_data(as_text=True)
    assert "No questions match these filters" in html


def test_bank_ignores_unknown_filters(client, content):
    assert client.get("/questions?category=<script>&difficulty=x&status=y").status_code == 200


def test_progress_page(app, client, content):
    signed_in(client, app, score=150, solved=1)
    html = client.get("/progress").get_data(as_text=True)
    for text in ("By category", "By difficulty", "Recommended learning path", "Answer streak"):
        assert text in html


@pytest.mark.parametrize("mode", ["study", "incident"])
def test_mode_links_redirect_to_recommendation(client, content, mode):
    response = client.get(f"/{mode}")
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/play/{content}?mode={mode}")


def test_mode_link_when_everything_solved(app, client, content):
    signed_in(client, app)
    with app.app_context():
        user = db.session.query(User).one()
        for q in db.session.query(Question):
            give_progress(user, q, "solved", 150)
        db.session.commit()
    response = client.get("/study")
    assert response.status_code == 302 and response.headers["Location"].endswith("/questions")
