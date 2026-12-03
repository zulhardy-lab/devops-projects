import os
import re
import sys
import tempfile

import pytest

_db_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_db_file.close()
os.environ["DATABASE_URI"] = "sqlite:///" + _db_file.name.replace("\\", "/")
os.environ["SECRET_KEY"] = "test-only-key"
os.environ["AUTHOR_USERNAME"] = "alice"

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "app"))

import flask_app  # noqa: E402
from flask_app import Comment, Post, Reply, User, app, db, limiter  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402


@pytest.fixture(autouse=True)
def clean_database():
    app.config["TESTING"] = True
    limiter.enabled = False
    with app.app_context():
        db.drop_all()
        db.create_all()
        db.session.add(
            User(username="alice", password=generate_password_hash("correct-horse"))
        )
        db.session.add(
            User(username="carol", password=generate_password_hash("correct-horse"))
        )
        db.session.commit()
    limiter.reset()
    yield


@pytest.fixture
def client():
    return app.test_client()


def csrf_token(client, path="/login"):
    page = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)


def login(client, username="alice", password="correct-horse"):
    return client.post(
        "/login",
        data={"username": username, "password": password,
              "csrf_token": csrf_token(client)},
    )


def make_post(title="Test post", content="post content"):
    with app.app_context():
        post = Post(title=title, content=content)
        db.session.add(post)
        db.session.commit()
        return post.id


def first_post_id():
    with app.app_context():
        post = Post.query.order_by(Post.id).first()
    return post.id if post else make_post()


def post_comment(client, text, post_id=None):
    post_id = post_id or first_post_id()
    return client.post(
        f"/posts/{post_id}/comments",
        data={"contents": text, "csrf_token": csrf_token(client, "/")},
    )


# --- existing behaviour -------------------------------------------------

def test_visitor_sees_home_page_and_login_prompt(client):
    page = client.get("/")
    assert page.status_code == 200
    assert b"Login" in page.data


def test_visitor_cannot_post_comment(client):
    response = client.post(
        f"/posts/{first_post_id()}/comments",
        data={"contents": "hi", "csrf_token": csrf_token(client)},
    )
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    with app.app_context():
        assert Comment.query.count() == 0


def test_login_success_sets_session(client):
    response = login(client)
    assert response.status_code == 302
    page = client.get("/").get_data(as_text=True)
    assert "alice" in page and "Logout" in page


def test_login_failure_shows_error_and_no_session(client):
    response = login(client, password="wrong")
    assert response.status_code == 401
    assert b"Invalid username or password" in response.data
    assert b"Logout" not in client.get("/").data


def test_logged_in_user_can_comment(client):
    login(client)
    assert post_comment(client, "hello world").status_code == 302
    assert b"hello world" in client.get("/").data


def test_logout_clears_session(client):
    login(client)
    client.get("/logout")
    assert b"Logout" not in client.get("/").data


def test_comments_listed_newest_first(client):
    login(client)
    post_comment(client, "first-comment")
    post_comment(client, "second-comment")
    page = client.get("/").get_data(as_text=True)
    assert page.index("second-comment") < page.index("first-comment")


def test_comment_html_is_escaped(client):
    login(client)
    post_comment(client, "<script>alert(1)</script>")
    assert b"<script>alert(1)</script>" not in client.get("/").data


# --- comment validation -------------------------------------------------

def test_empty_comment_rejected(client):
    login(client)
    post_comment(client, "   ")
    with app.app_context():
        assert Comment.query.count() == 0


def test_overlong_comment_rejected(client):
    login(client)
    post_comment(client, "x" * 4097)
    with app.app_context():
        assert Comment.query.count() == 0


# --- CSRF ---------------------------------------------------------------

def test_login_without_csrf_token_rejected(client):
    response = client.post(
        "/login", data={"username": "alice", "password": "correct-horse"}
    )
    assert response.status_code == 400
    assert b"Logout" not in client.get("/").data


def test_comment_without_csrf_token_rejected(client):
    login(client)
    assert client.post(
        f"/posts/{first_post_id()}/comments", data={"contents": "no token"}
    ).status_code == 400
    with app.app_context():
        assert Comment.query.count() == 0


def test_register_without_csrf_token_rejected(client):
    response = client.post(
        "/register",
        data={"username": "bob_1", "password": "longenough1",
              "confirm_password": "longenough1"},
    )
    assert response.status_code == 400
    with app.app_context():
        assert User.query.filter_by(username="bob_1").first() is None


# --- registration -------------------------------------------------------

def register(client, username="bob_1", password="longenough1",
             confirm=None, honeypot=""):
    return client.post(
        "/register",
        data={"username": username, "password": password,
              "confirm_password": password if confirm is None else confirm,
              "website": honeypot,
              "csrf_token": csrf_token(client, "/register")},
    )


def test_register_page_loads(client):
    assert client.get("/register").status_code == 200


def test_register_success_creates_hashed_user_and_logs_in(client):
    response = register(client)
    assert response.status_code == 302
    with app.app_context():
        user = User.query.filter_by(username="bob_1").first()
        assert user is not None
        assert user.password != "longenough1"
    assert b"bob_1" in client.get("/").data


@pytest.mark.parametrize("name", ["ab", "a" * 31, "bad name", "bad<name>", ""])
def test_register_rejects_invalid_username(client, name):
    response = register(client, username=name)
    assert response.status_code == 400
    with app.app_context():
        assert User.query.count() == 2


def test_register_rejects_short_password(client):
    assert register(client, password="short").status_code == 400


def test_register_rejects_mismatched_confirmation(client):
    assert register(client, confirm="different-pass").status_code == 400


def test_register_rejects_duplicate_username_case_insensitive(client):
    response = register(client, username="ALICE")
    assert response.status_code == 400
    assert b"unavailable" in response.data
    with app.app_context():
        assert User.query.count() == 2


def test_register_honeypot_creates_no_account(client):
    register(client, honeypot="http://spam.example")
    with app.app_context():
        assert User.query.filter_by(username="bob_1").first() is None


# --- rate limiting ------------------------------------------------------

def test_registration_rate_limited():
    limiter.enabled = True
    limiter.reset()
    client = app.test_client()
    statuses = [register(client, username=f"user_{i}").status_code
                for i in range(7)]
    assert 429 in statuses


def test_login_rate_limited():
    limiter.enabled = True
    limiter.reset()
    client = app.test_client()
    statuses = [login(client, password="wrong").status_code for _ in range(15)]
    assert 429 in statuses


# --- author replies -----------------------------------------------------

def add_comment_as(client, username, text="a question"):
    login(client, username=username)
    post_comment(client, text)
    with app.app_context():
        return Comment.query.order_by(Comment.id.desc()).first().id


def post_reply(client, comment_id, text):
    return client.post(
        f"/comments/{comment_id}/reply",
        data={"contents": text, "csrf_token": csrf_token(client, "/")},
    )


def test_author_can_reply_and_reply_is_shown(client):
    comment_id = add_comment_as(client, "alice")
    assert post_reply(client, comment_id, "thanks for asking").status_code == 302
    page = client.get("/").get_data(as_text=True)
    assert "thanks for asking" in page
    assert "Author" in page


def test_author_can_post_several_replies(client):
    comment_id = add_comment_as(client, "alice")
    post_reply(client, comment_id, "reply-one")
    post_reply(client, comment_id, "reply-two")
    with app.app_context():
        assert Reply.query.filter_by(comment_id=comment_id).count() == 2


def test_non_author_cannot_reply(client):
    comment_id = add_comment_as(client, "carol")
    assert post_reply(client, comment_id, "sneaky").status_code == 403
    with app.app_context():
        assert Reply.query.count() == 0


def test_visitor_cannot_reply(client):
    with app.app_context():
        db.session.add(Comment(content="hello"))
        db.session.commit()
        comment_id = Comment.query.first().id
    response = client.post(
        f"/comments/{comment_id}/reply",
        data={"contents": "x", "csrf_token": csrf_token(client)},
    )
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    with app.app_context():
        assert Reply.query.count() == 0


def test_reply_form_only_shown_to_author(client):
    add_comment_as(client, "carol")
    assert b"Reply" not in client.get("/").data.replace(b"Replies", b"")
    client.get("/logout")
    login(client, username="alice")
    assert b"Reply" in client.get("/").data


def test_reply_requires_csrf_token(client):
    comment_id = add_comment_as(client, "alice")
    response = client.post(
        f"/comments/{comment_id}/reply", data={"contents": "no token"}
    )
    assert response.status_code == 400


def test_reply_to_missing_comment_is_404(client):
    login(client)
    assert post_reply(client, 9999, "hi").status_code == 404


def test_empty_reply_rejected(client):
    comment_id = add_comment_as(client, "alice")
    post_reply(client, comment_id, "   ")
    with app.app_context():
        assert Reply.query.count() == 0


def test_reply_html_is_escaped(client):
    comment_id = add_comment_as(client, "alice")
    post_reply(client, comment_id, "<script>alert(2)</script>")
    assert b"<script>alert(2)</script>" not in client.get("/").data


def test_nobody_can_reply_when_author_not_configured(client):
    comment_id = add_comment_as(client, "alice")
    saved = flask_app.AUTHOR_USERNAME
    flask_app.AUTHOR_USERNAME = None
    try:
        assert post_reply(client, comment_id, "x").status_code == 403
    finally:
        flask_app.AUTHOR_USERNAME = saved


# --- poster name and deletion ------------------------------------------

def latest_comment_id():
    with app.app_context():
        return Comment.query.order_by(Comment.id.desc()).first().id


def delete_comment(client, comment_id, token_page="/"):
    return client.post(
        f"/comments/{comment_id}/delete",
        data={"csrf_token": csrf_token(client, token_page)},
    )


def comment_count():
    with app.app_context():
        return Comment.query.count()


def test_comment_shows_poster_username(client):
    login(client, username="carol")
    post_comment(client, "hello from carol")
    page = client.get("/").get_data(as_text=True)
    assert "carol" in page and "hello from carol" in page
    with app.app_context():
        assert Comment.query.first().username == "carol"


def test_legacy_comment_without_username_shows_earlier_comment(client):
    pid = make_post()
    with app.app_context():
        db.session.add(Comment(content="old one", post_id=pid))
        db.session.commit()
    assert b"Earlier comment" in client.get("/").data


def test_owner_can_delete_own_comment(client):
    login(client, username="carol")
    post_comment(client, "mine")
    cid = latest_comment_id()
    assert delete_comment(client, cid).status_code == 302
    assert comment_count() == 0


def test_author_can_delete_any_comment(client):
    login(client, username="carol")
    post_comment(client, "carol says hi")
    cid = latest_comment_id()
    client.get("/logout")
    login(client, username="alice")
    assert delete_comment(client, cid).status_code == 302
    assert comment_count() == 0


def test_other_user_cannot_delete_comment(client):
    login(client, username="alice")
    post_comment(client, "alice comment")
    cid = latest_comment_id()
    client.get("/logout")
    login(client, username="carol")
    assert delete_comment(client, cid).status_code == 403
    assert comment_count() == 1


def test_visitor_cannot_delete_comment(client):
    login(client, username="carol")
    post_comment(client, "x")
    cid = latest_comment_id()
    client.get("/logout")
    response = delete_comment(client, cid, token_page="/login")
    assert response.status_code == 302 and "/login" in response.headers["Location"]
    assert comment_count() == 1


def test_only_author_can_delete_legacy_comment(client):
    pid = make_post()
    with app.app_context():
        db.session.add(Comment(content="legacy", post_id=pid))
        db.session.commit()
    cid = latest_comment_id()
    login(client, username="carol")
    assert delete_comment(client, cid).status_code == 403
    client.get("/logout")
    login(client, username="alice")
    assert delete_comment(client, cid).status_code == 302
    assert comment_count() == 0


def test_delete_removes_replies_too(client):
    login(client, username="alice")
    post_comment(client, "question")
    cid = latest_comment_id()
    post_reply(client, cid, "answer")
    delete_comment(client, cid)
    with app.app_context():
        assert Reply.query.count() == 0


def test_delete_requires_csrf_token(client):
    login(client, username="carol")
    post_comment(client, "x")
    cid = latest_comment_id()
    assert client.post(f"/comments/{cid}/delete").status_code == 400
    assert comment_count() == 1


def test_delete_missing_comment_is_404(client):
    login(client)
    assert delete_comment(client, 9999).status_code == 404


def test_confirmation_page_shows_comment_and_does_not_delete(client):
    login(client, username="carol")
    post_comment(client, "to be confirmed")
    cid = latest_comment_id()
    page = client.get(f"/comments/{cid}/delete")
    assert page.status_code == 200
    assert b"cannot be undone" in page.data and b"to be confirmed" in page.data
    assert comment_count() == 1


def test_confirmation_page_forbidden_for_non_owner(client):
    login(client, username="alice")
    post_comment(client, "alice comment")
    cid = latest_comment_id()
    client.get("/logout")
    login(client, username="carol")
    assert client.get(f"/comments/{cid}/delete").status_code == 403


def test_delete_button_shown_only_to_permitted_users(client):
    login(client, username="carol")
    post_comment(client, "carol's comment")
    assert b"Delete" in client.get("/").data
    client.get("/logout")
    assert b"Delete" not in client.get("/").data
    login(client, username="alice")
    assert b"Delete" in client.get("/").data


def test_startup_migration_adds_username_column_and_keeps_data():
    from sqlalchemy import inspect, text
    with app.app_context():
        db.drop_all()
        db.session.execute(text(
            "CREATE TABLE comments (id INTEGER PRIMARY KEY, content VARCHAR(4096))"
        ))
        db.session.execute(text("INSERT INTO comments (content) VALUES ('kept')"))
        db.session.commit()
        db.create_all()
        flask_app.ensure_schema_updates()
        columns = [c["name"] for c in inspect(db.engine).get_columns("comments")]
        assert {"username", "post_id", "created_at"} <= set(columns)
        reply_columns = [c["name"] for c in inspect(db.engine).get_columns("replies")]
        assert "created_at" in reply_columns
        assert Comment.query.first().content == "kept"
        flask_app.ensure_schema_updates()


# --- blog posts ---------------------------------------------------------

def create_post(client, title="My title", content="post body", token_page="/login"):
    return client.post(
        "/posts",
        data={"title": title, "contents": content,
              "csrf_token": csrf_token(client, token_page)},
    )


def post_count():
    with app.app_context():
        return Post.query.count()


def latest_post_id():
    with app.app_context():
        return Post.query.order_by(Post.id.desc()).first().id


def test_author_creates_post_and_visitor_sees_it(client):
    login(client)
    assert create_post(client, "Hello blog", "first entry").status_code == 302
    client.get("/logout")
    page = client.get("/").get_data(as_text=True)
    assert "Hello blog" in page and "first entry" in page
    assert "<time" in page


def test_post_title_is_optional(client):
    login(client)
    create_post(client, title="", content="untitled entry")
    assert b"untitled entry" in client.get("/").data
    assert post_count() == 1


def test_non_author_cannot_create_post(client):
    login(client, username="carol")
    assert create_post(client).status_code == 403
    assert post_count() == 0


def test_visitor_cannot_create_post(client):
    response = create_post(client, token_page="/login")
    assert response.status_code == 302 and "/login" in response.headers["Location"]
    assert post_count() == 0


def test_create_post_requires_csrf_token(client):
    login(client)
    response = client.post("/posts", data={"title": "t", "contents": "c"})
    assert response.status_code == 400
    assert post_count() == 0


def test_empty_post_rejected(client):
    login(client)
    create_post(client, content="   ")
    assert post_count() == 0


def test_overlong_post_and_title_rejected(client):
    login(client)
    create_post(client, content="x" * 8001)
    create_post(client, title="t" * 201)
    assert post_count() == 0


def test_post_html_is_escaped(client):
    login(client)
    create_post(client, "<b>t</b>", "<script>alert(3)</script>")
    page = client.get("/").data
    assert b"<script>alert(3)</script>" not in page
    assert b"<b>t</b>" not in page


def test_posts_listed_newest_first(client):
    login(client)
    create_post(client, "older-post", "a")
    create_post(client, "newer-post", "b")
    page = client.get("/").get_data(as_text=True)
    assert page.index("newer-post") < page.index("older-post")


def test_new_post_form_only_shown_to_author(client):
    assert b"New post" not in client.get("/").data
    login(client, username="carol")
    assert b"New post" not in client.get("/").data
    client.get("/logout")
    login(client)
    assert b"New post" in client.get("/").data


def test_author_can_edit_post(client):
    login(client)
    create_post(client, "Old title", "old body")
    pid = latest_post_id()
    page = client.get(f"/posts/{pid}/edit")
    assert page.status_code == 200 and b"old body" in page.data
    response = client.post(
        f"/posts/{pid}/edit",
        data={"title": "New title", "contents": "new body",
              "csrf_token": csrf_token(client, f"/posts/{pid}/edit")},
    )
    assert response.status_code == 302
    home = client.get("/").get_data(as_text=True)
    assert "New title" in home and "new body" in home and "old body" not in home
    assert "Edited" in home


def test_non_author_cannot_edit_post(client):
    login(client)
    create_post(client)
    pid = latest_post_id()
    client.get("/logout")
    login(client, username="carol")
    assert client.get(f"/posts/{pid}/edit").status_code == 403
    response = client.post(
        f"/posts/{pid}/edit",
        data={"title": "x", "contents": "hacked", "csrf_token": csrf_token(client)},
    )
    assert response.status_code == 403
    with app.app_context():
        assert Post.query.first().content == "post body"


def test_edit_with_empty_content_rejected(client):
    login(client)
    create_post(client, content="keep me")
    pid = latest_post_id()
    client.post(
        f"/posts/{pid}/edit",
        data={"title": "t", "contents": " ",
              "csrf_token": csrf_token(client, f"/posts/{pid}/edit")},
    )
    with app.app_context():
        assert Post.query.first().content == "keep me"


def test_edit_or_delete_missing_post_is_404(client):
    login(client)
    assert client.get("/posts/9999/edit").status_code == 404
    assert client.get("/posts/9999/delete").status_code == 404


def test_author_can_delete_post_after_confirmation(client):
    login(client)
    create_post(client)
    pid = latest_post_id()
    page = client.get(f"/posts/{pid}/delete")
    assert page.status_code == 200 and b"cannot be undone" in page.data
    assert post_count() == 1
    response = client.post(
        f"/posts/{pid}/delete",
        data={"csrf_token": csrf_token(client, f"/posts/{pid}/delete")},
    )
    assert response.status_code == 302
    assert post_count() == 0


def test_non_author_cannot_delete_post(client):
    login(client)
    create_post(client)
    pid = latest_post_id()
    client.get("/logout")
    login(client, username="carol")
    assert client.get(f"/posts/{pid}/delete").status_code == 403
    response = client.post(
        f"/posts/{pid}/delete", data={"csrf_token": csrf_token(client)}
    )
    assert response.status_code == 403
    assert post_count() == 1


def test_delete_post_requires_csrf_token(client):
    login(client)
    create_post(client)
    pid = latest_post_id()
    assert client.post(f"/posts/{pid}/delete").status_code == 400
    assert post_count() == 1


def test_nobody_can_post_when_author_not_configured(client):
    login(client)
    saved = flask_app.AUTHOR_USERNAME
    flask_app.AUTHOR_USERNAME = None
    try:
        assert create_post(client).status_code == 403
    finally:
        flask_app.AUTHOR_USERNAME = saved


def test_comments_appear_inside_their_post_card(client):
    first = make_post("First post", "a")
    second = make_post("Second post", "b")
    login(client, username="carol")
    post_comment(client, "comment-on-first", post_id=first)
    post_comment(client, "comment-on-second", post_id=second)
    page = client.get("/").get_data(as_text=True)
    cards = page.split('<article class="card post-card"')[1:]
    by_title = {("First post" if "First post" in c else "Second post"): c for c in cards}
    assert "comment-on-first" in by_title["First post"]
    assert "comment-on-first" not in by_title["Second post"]
    assert "comment-on-second" in by_title["Second post"]


def test_comment_on_missing_post_is_404(client):
    login(client)
    assert post_comment(client, "x", post_id=9999).status_code == 404


def test_visitor_sees_login_prompt_instead_of_comment_box(client):
    make_post()
    page = client.get("/").get_data(as_text=True)
    assert "sign up to add a comment" in page and 'name="contents"' not in page


def test_new_comment_has_timestamp_shown(client):
    login(client, username="carol")
    post_comment(client, "timed")
    with app.app_context():
        assert Comment.query.first().created_at is not None
    assert "just now" in client.get("/").get_data(as_text=True)


@pytest.mark.parametrize("seconds,expected", [
    (5, "just now"), (120, "2m"), (7200, "2h"), (3 * 86400, "3d"),
])
def test_time_ago_formatting(seconds, expected):
    from datetime import timedelta
    assert flask_app.time_ago(flask_app.utc_now() - timedelta(seconds=seconds)) == expected


def test_time_ago_old_dates_show_calendar_date_and_none_is_blank():
    from datetime import timedelta
    old = flask_app.utc_now() - timedelta(days=30)
    assert flask_app.time_ago(old) == old.strftime("%d %b %Y")
    assert flask_app.time_ago(None) == ""


def test_reply_has_timestamp(client):
    cid = add_comment_as(client, "alice")
    post_reply(client, cid, "answer")
    with app.app_context():
        assert Reply.query.first().created_at is not None


def test_deleting_post_deletes_its_comments_and_replies(client):
    login(client)
    post_comment(client, "a comment")
    cid = latest_comment_id()
    post_reply(client, cid, "a reply")
    pid = first_post_id()
    client.post(
        f"/posts/{pid}/delete",
        data={"csrf_token": csrf_token(client, f"/posts/{pid}/delete")},
    )
    with app.app_context():
        assert Post.query.count() == 0
        assert Comment.query.count() == 0
        assert Reply.query.count() == 0


def test_deleting_post_leaves_other_posts_comments(client):
    keep = make_post("Keep")
    drop = make_post("Drop")
    login(client)
    post_comment(client, "keep-me", post_id=keep)
    post_comment(client, "drop-me", post_id=drop)
    client.post(
        f"/posts/{drop}/delete",
        data={"csrf_token": csrf_token(client, f"/posts/{drop}/delete")},
    )
    with app.app_context():
        assert [c.content for c in Comment.query.all()] == ["keep-me"]


def test_legacy_comments_attach_to_oldest_post_when_first_post_is_created(client):
    with app.app_context():
        db.session.add(Comment(content="old comment"))
        db.session.commit()
    login(client)
    create_post(client, "First ever", "body")
    with app.app_context():
        comment = Comment.query.first()
        assert comment.post_id == Post.query.order_by(Post.id).first().id
    assert b"old comment" in client.get("/").data


# --- configuration ------------------------------------------------------

def test_app_refuses_to_start_without_secret_key():
    import importlib
    saved = os.environ.pop("SECRET_KEY")
    try:
        with pytest.raises(RuntimeError):
            importlib.reload(flask_app)
    finally:
        os.environ["SECRET_KEY"] = saved
        importlib.reload(flask_app)
