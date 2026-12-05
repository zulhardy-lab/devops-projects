"""Re-syncing edited content after people have answered it (final review, Critical 1).

A correct submission points at the accepted answer it matched. Editing that question later must not make
`flask ltq prepare` fail on the foreign key, or every deploy after it would fail.
"""
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

from helpers import make_user
from linux_quiz.extensions import db
from linux_quiz.models import AcceptedAnswer, Question, Submission
from linux_quiz.services import play
from linux_quiz.services.content_loader import ContentSet, load_all, sync

CONTENT = load_all(Path(__file__).resolve().parent.parent / "app" / "content")
SLUG = "memory-slow-website"
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _with_edit(**changes) -> ContentSet:
    questions = tuple(replace(q, **changes) if q.slug == SLUG else q for q in CONTENT.questions)
    return replace(CONTENT, questions=questions)


def _solve() -> Submission:
    user = make_user()
    question = db.session.query(Question).filter_by(slug=SLUG).one()
    attempt = play.start(user, question, "study", NOW)
    assert play.submit(attempt, "free -h", NOW).correct
    return db.session.query(Submission).filter_by(attempt_id=attempt.id, is_correct=True).one()


def test_foreign_keys_are_enforced_on_sqlite(app):
    with app.app_context():
        if db.engine.dialect.name == "sqlite":
            assert db.session.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_edit_keeps_matched_answer(app):
    with app.app_context():
        sync(CONTENT)
        submission = _solve()
        matched = submission.matched_answer_id
        sync(_with_edit(title="The website is very slow"))  # any edit changes the content hash
        db.session.expire_all()
        assert db.session.get(Submission, submission.id).matched_answer_id == matched
        assert db.session.get(AcceptedAnswer, matched).value == "free -h"


def test_removed_answer_unlinks_submission(app):
    with app.app_context():
        sync(CONTENT)
        submission = _solve()
        spec = next(q for q in CONTENT.questions if q.slug == SLUG)
        sync(_with_edit(accepted=tuple(a for a in spec.accepted if a.value != "free -h")))
        db.session.expire_all()
        assert db.session.get(Submission, submission.id).matched_answer_id is None
        question = db.session.query(Question).filter_by(slug=SLUG).one()
        assert "free -h" not in [a.value for a in question.answers]
