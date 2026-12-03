import hmac
import os
import re
import secrets
from datetime import datetime, timezone

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
    session
)

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,30}$")
MIN_PASSWORD_LENGTH = 8
MAX_COMMENT_LENGTH = 4096
MAX_POST_LENGTH = 8000
MAX_POST_TITLE_LENGTH = 200

app = Flask(__name__)

# Fail safe: without a real secret key, sessions and CSRF tokens can be forged.
secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    raise RuntimeError(
        "SECRET_KEY environment variable is not set. "
        "Set it to a long random string before starting the app."
    )
app.secret_key = secret_key

# Only this logged-in user may reply to comments. Unset means nobody can.
AUTHOR_USERNAME = os.environ.get("AUTHOR_USERNAME")

SQLALCHEMY_DATABASE_URI = os.environ.get(
    "DATABASE_URI",
    "sqlite:////home/VoodooKing/mysite/comments.db"
)

app.config["SQLALCHEMY_DATABASE_URI"] = SQLALCHEMY_DATABASE_URI
app.config["SQLALCHEMY_POOL_RECYCLE"] = 299
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

# In-memory counters are per worker process, so limits are approximate when
# the host runs several workers.
limiter = Limiter(get_remote_address, app=app, default_limits=[])


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)


class Comment(db.Model):
    __tablename__ = "comments"

    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.String(4096))
    # Null for comments posted before authors were recorded.
    username = db.Column(db.String(80))
    # Null for comments created before comments belonged to posts.
    post_id = db.Column(db.Integer, db.ForeignKey("posts.id"))
    # Null for comments created before timestamps were recorded.
    created_at = db.Column(db.DateTime, default=utc_now)
    replies = db.relationship(
        "Reply",
        order_by="Reply.id",
        lazy="selectin",
        cascade="all"
    )


class Reply(db.Model):
    __tablename__ = "replies"

    id = db.Column(db.Integer, primary_key=True)
    comment_id = db.Column(
        db.Integer,
        db.ForeignKey("comments.id"),
        nullable=False
    )
    content = db.Column(db.String(4096), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now)


class Post(db.Model):
    __tablename__ = "posts"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(MAX_POST_TITLE_LENGTH))
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(db.DateTime)
    comments = db.relationship(
        "Comment",
        order_by="Comment.id.desc()",
        lazy="selectin",
        cascade="all"
    )


def ensure_column(table, column, definition):
    # create_all() never adds columns to existing tables, so add them here.
    columns = [c["name"] for c in inspect(db.engine).get_columns(table)]
    if column not in columns:
        db.session.execute(
            text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        )
        db.session.commit()


def attach_legacy_comments():
    # Comments from before posts existed belong to the oldest post.
    db.session.execute(text(
        "UPDATE comments SET post_id = (SELECT MIN(id) FROM posts) "
        "WHERE post_id IS NULL AND EXISTS (SELECT 1 FROM posts)"
    ))
    db.session.commit()


def ensure_schema_updates():
    ensure_column("comments", "username", "VARCHAR(80)")
    ensure_column("comments", "post_id", "INTEGER REFERENCES posts(id)")
    ensure_column("comments", "created_at", "DATETIME")
    ensure_column("replies", "created_at", "DATETIME")
    attach_legacy_comments()


# Creates only what is missing; never drops or rewrites existing data.
with app.app_context():
    db.create_all()
    ensure_schema_updates()


def is_author():
    return bool(AUTHOR_USERNAME) and session.get("username") == AUTHOR_USERNAME


def is_author_name(name):
    return bool(AUTHOR_USERNAME) and name == AUTHOR_USERNAME


def can_delete(comment):
    if is_author():
        return True
    username = session.get("username")
    return bool(username) and comment.username == username


def get_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@app.context_processor
def inject_csrf_token():
    return {
        "csrf_token": get_csrf_token,
        "is_author": is_author,
        "is_author_name": is_author_name,
        "can_delete": can_delete
    }


@app.template_filter("time_ago")
def time_ago(value):
    if not value:
        return ""

    seconds = (utc_now() - value).total_seconds()

    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)}m"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h"
    if seconds < 7 * 86400:
        return f"{int(seconds // 86400)}d"
    return value.strftime("%d %b %Y")


@app.template_filter("avatar_class")
def avatar_class(name):
    if not name:
        return "bg-grey"
    return ("bg-teal", "bg-blue", "bg-purple")[sum(map(ord, name)) % 3]


@app.before_request
def reject_forged_posts():
    if request.method != "POST":
        return None

    expected = session.get("csrf_token", "")
    submitted = request.form.get("csrf_token", "")

    if not expected or not hmac.compare_digest(expected, submitted):
        abort(400, description="Your session expired. Please go back and try again.")

    return None


@app.errorhandler(400)
def bad_request(error):
    return render_template(
        "error.html",
        title="Request not accepted",
        message=error.description
    ), 400


@app.errorhandler(403)
def forbidden(error):
    return render_template(
        "error.html",
        title="Not allowed",
        message="You do not have permission to do that."
    ), 403


@app.errorhandler(404)
def not_found(error):
    return render_template(
        "error.html",
        title="Not found",
        message="That page or comment does not exist."
    ), 404


@app.errorhandler(429)
def too_many_requests(error):
    return render_template(
        "error.html",
        title="Too many attempts",
        message="Please wait a while and try again."
    ), 429


def render_index():
    return render_template(
        "main_page.html",
        posts=Post.query.order_by(Post.id.desc()).all(),
        comments=Comment.query.order_by(Comment.id.desc()).all(),
        username=session.get("username")
    )


@app.route("/")
def index():
    return render_index()


@app.route("/posts/<int:post_id>/comments", methods=["POST"])
def create_comment(post_id):

    # Only logged-in users can post comments
    if "username" not in session:
        return redirect(url_for("login"))

    post = db.get_or_404(Post, post_id)
    back_to_post = url_for("index", _anchor=f"post-{post.id}")

    content = request.form.get("contents", "").strip()

    if not content:
        flash("Comment cannot be empty.", "error")
        return redirect(back_to_post)

    if len(content) > MAX_COMMENT_LENGTH:
        flash(
            f"Comment is too long (maximum {MAX_COMMENT_LENGTH} characters).",
            "error"
        )
        return redirect(back_to_post)

    db.session.add(
        Comment(
            post_id=post.id,
            content=content,
            username=session["username"]
        )
    )
    db.session.commit()

    flash("Comment posted.", "success")
    return redirect(back_to_post)


@app.route("/comments/<int:comment_id>/reply", methods=["POST"])
def reply_to_comment(comment_id):

    if "username" not in session:
        return redirect(url_for("login"))

    if not is_author():
        abort(403)

    comment = db.get_or_404(Comment, comment_id)

    content = request.form.get("contents", "").strip()

    if not content:
        flash("Reply cannot be empty.", "error")
    elif len(content) > MAX_COMMENT_LENGTH:
        flash(
            f"Reply is too long (maximum {MAX_COMMENT_LENGTH} characters).",
            "error"
        )
    else:
        db.session.add(Reply(comment_id=comment.id, content=content))
        db.session.commit()
        flash("Reply posted.", "success")

    return redirect(url_for("index", _anchor=f"post-{comment.post_id}"))


@app.route("/comments/<int:comment_id>/delete", methods=["GET", "POST"])
def delete_comment(comment_id):

    if "username" not in session:
        return redirect(url_for("login"))

    comment = db.get_or_404(Comment, comment_id)

    if not can_delete(comment):
        abort(403)

    if request.method == "POST":
        post_id = comment.post_id
        db.session.delete(comment)
        db.session.commit()
        flash("Comment deleted.", "success")
        return redirect(url_for("index", _anchor=f"post-{post_id}"))

    return render_template(
        "confirm_delete.html",
        heading="Delete this comment?",
        warning=(
            "This will permanently delete the comment and any replies "
            "to it. This cannot be undone."
        ),
        preview=comment.content
    )


def require_author():
    if "username" not in session:
        return redirect(url_for("login"))

    if not is_author():
        abort(403)

    return None


def read_post_form():
    title = request.form.get("title", "").strip()
    content = request.form.get("contents", "").strip()

    if not content:
        return title, content, "A post needs some text."

    if len(content) > MAX_POST_LENGTH:
        return title, content, (
            f"Post is too long (maximum {MAX_POST_LENGTH} characters)."
        )

    if len(title) > MAX_POST_TITLE_LENGTH:
        return title, content, (
            f"Title is too long (maximum {MAX_POST_TITLE_LENGTH} characters)."
        )

    return title, content, None


@app.route("/posts", methods=["POST"])
def create_post():

    denied = require_author()
    if denied:
        return denied

    title, content, error = read_post_form()

    if error:
        flash(error, "error")
    else:
        db.session.add(Post(title=title or None, content=content))
        db.session.commit()
        attach_legacy_comments()
        flash("Post published.", "success")

    return redirect(url_for("index"))


@app.route("/posts/<int:post_id>/edit", methods=["GET", "POST"])
def edit_post(post_id):

    denied = require_author()
    if denied:
        return denied

    post = db.get_or_404(Post, post_id)

    if request.method == "POST":
        title, content, error = read_post_form()

        if error:
            return render_template(
                "edit_post.html",
                post=post,
                title_value=title,
                content_value=content,
                error=error
            ), 400

        post.title = title or None
        post.content = content
        post.updated_at = utc_now()
        db.session.commit()
        flash("Post updated.", "success")
        return redirect(url_for("index"))

    return render_template(
        "edit_post.html",
        post=post,
        title_value=post.title or "",
        content_value=post.content
    )


@app.route("/posts/<int:post_id>/delete", methods=["GET", "POST"])
def delete_post(post_id):

    denied = require_author()
    if denied:
        return denied

    post = db.get_or_404(Post, post_id)

    if request.method == "POST":
        db.session.delete(post)
        db.session.commit()
        flash("Post deleted.", "success")
        return redirect(url_for("index"))

    return render_template(
        "confirm_delete.html",
        heading="Delete this post?",
        warning=(
            "This will permanently delete the post, all its comments and "
            "all replies to them. This cannot be undone."
        ),
        preview=post.title or post.content[:200]
    )


@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():

    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        user = User.query.filter_by(
            username=username
        ).first()

        if user and check_password_hash(
            user.password,
            password
        ):
            session.clear()
            session["username"] = username
            return redirect(url_for("index"))

        return render_template(
            "login.html",
            error="Invalid username or password."
        ), 401

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def register():

    if request.method == "POST":

        # Hidden field that only bots fill in: pretend it worked.
        if request.form.get("website"):
            return redirect(url_for("index"))

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        error = None

        if not USERNAME_PATTERN.match(username):
            error = (
                "Username must be 3-30 characters: "
                "letters, numbers and underscores only."
            )
        elif len(password) < MIN_PASSWORD_LENGTH:
            error = f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        elif password != confirm_password:
            error = "Passwords do not match."
        elif User.query.filter(
            db.func.lower(User.username) == username.lower()
        ).first():
            error = "That username is unavailable."

        if not error:
            db.session.add(
                User(
                    username=username,
                    password=generate_password_hash(password)
                )
            )
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                error = "That username is unavailable."

        if error:
            return render_template(
                "register.html",
                error=error,
                username=username
            ), 400

        session.clear()
        session["username"] = username
        return redirect(url_for("index"))

    return render_template("register.html")


@app.route("/logout")
def logout():

    session.pop("username", None)

    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run()
