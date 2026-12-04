import pytest
from sqlalchemy.exc import IntegrityError

from helpers import make_question, make_user
from linux_quiz.extensions import db
from linux_quiz.models import Attempt, User


def _attempt(user, question, mode="study", status="open"):
    attempt = Attempt(user_id=user.id, question_id=question.id, mode=mode, status=status)
    db.session.add(attempt)
    db.session.flush()
    return attempt


def test_one_open_attempt_per_mode(db_session):
    user, question = make_user(), make_question()
    _attempt(user, question)
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            _attempt(user, question)


def test_open_attempt_in_other_mode_or_after_finish_is_allowed(db_session):
    user, question = make_user(), make_question()
    first = _attempt(user, question)
    _attempt(user, question, mode="incident")
    first.status = "solved"
    db_session.flush()
    _attempt(user, question)


def test_kind_check_constraint(db_session):
    db_session.add(User(token_hash="a" * 64, kind="admin"))
    with pytest.raises(IntegrityError):
        db_session.flush()
