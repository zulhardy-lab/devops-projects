"""Playing one question. GET starts or resumes an attempt; every POST names its attempt by id, so a repeated
submit lands on the closed attempt and gets its stored result. JSON for play.js, 303 redirects without JS."""
from flask import abort, g, jsonify, redirect, render_template, request, url_for

from linux_quiz.blueprints.play import bp
from linux_quiz.extensions import db, limiter
from linux_quiz.models import Attempt, Question, Suggestion
from linux_quiz.models._types import MODES, utcnow
from linux_quiz.models.suggestion import MESSAGE_MAX
from linux_quiz.repositories import progress_repo, question_repo
from linux_quiz.security import client_ip
from linux_quiz.services import captcha, play
from linux_quiz.services.answer_matcher import AnswerTooLong
from linux_quiz.services.identity import TooManyNewVisitors, ensure_user
from linux_quiz.services.play_view import attempt_view


def _user_key() -> str:
    visitor = g.get("visitor")
    return f"user:{visitor.user.id}" if visitor and visitor.user else f"ip:{client_ip()}"


def _wants_json() -> bool:
    return request.accept_mimetypes.best_match(["application/json", "text/html"]) == "application/json"


def _question_or_404(slug: str) -> Question:
    question = question_repo.get_active_by_slug(slug)
    if question is None:
        abort(404)
    return question


def _attempt_or_404(question: Question) -> Attempt:
    attempt = _posted_attempt(question)
    play.expire_if_due(attempt, utcnow())
    return attempt


def _posted_attempt(question: Question) -> Attempt:
    """The posted attempt, if it belongs to this visitor and this question. A visitor with no users row has
    no attempts, so nothing is created here."""
    visitor = g.get("visitor")
    attempt_id = request.form.get("attempt_id", type=int)
    if visitor is None or visitor.user is None or attempt_id is None:
        abort(404)
    attempt = progress_repo.attempt_of(visitor.user.id, attempt_id)
    if attempt is None or attempt.question_id != question.id:
        abort(404)
    return attempt


def _error(status: int, message: str):
    if _wants_json():
        return jsonify(error=message), status
    abort(status)


def _respond(question: Question, attempt: Attempt, correct: bool, **extra):
    if not _wants_json():
        return redirect(url_for(".question", slug=question.slug, mode=attempt.mode, attempt=attempt.id), 303)
    view = attempt_view(question, attempt)
    return jsonify(status=attempt.status, correct=correct, points=attempt.points,
                   feedback_html=render_template("play/_feedback.html", **view), **extra)


def _page(question: Question, attempt: Attempt, **suggest):
    return render_template("play/question.html", sum_question=captcha.new_sum(question.slug),
                           **attempt_view(question, attempt), **suggest)


@bp.get("/<slug>")
def question(slug: str):
    q = _question_or_404(slug)
    mode = request.args.get("mode") if request.args.get("mode") in MODES else "study"
    try:
        user = ensure_user()
    except TooManyNewVisitors:
        return render_template("message.html", title="Try again shortly",
                               text="Too many new visitors from your network right now. Try again in a few "
                                    "minutes."), 429
    now = utcnow()
    attempt = None
    shown = request.args.get("attempt", type=int)
    if shown is not None:
        attempt = progress_repo.attempt_of(user.id, shown)
        if attempt is not None and attempt.question_id != q.id:
            attempt = None
    if attempt is None:
        # An incident whose deadline passed while the learner was away shows as timed out, not restarted.
        current = progress_repo.open_attempt(user.id, q.id, mode)
        if current is not None and play.expire_if_due(current, now):
            attempt = current
    if attempt is None:
        attempt = play.start(user, q, mode, now)
    else:
        play.expire_if_due(attempt, now)
    return _page(q, attempt, suggest_sent=request.args.get("sent") == "1")


@bp.post("/<slug>/submit")
@limiter.limit("30/minute", key_func=_user_key)
def submit(slug: str):
    q = _question_or_404(slug)
    attempt = _attempt_or_404(q)
    try:
        result = play.submit(attempt, request.form.get("answer", ""), utcnow())
    except AnswerTooLong:
        return _error(400, "Answers are limited to 200 characters.")
    except play.EmptyAnswer:
        if not _wants_json():
            return _respond(q, attempt, correct=False)
        return jsonify(error="Type a command first.", status=attempt.status), 422
    return _respond(q, attempt, correct=result.correct)


@bp.post("/<slug>/hint")
@limiter.limit("20/minute", key_func=_user_key)
def hint(slug: str):
    q = _question_or_404(slug)
    attempt = _attempt_or_404(q)
    try:
        text = play.request_hint(attempt)
    except play.NotAllowedInMode:
        return _error(403, "Hints are switched off in Incident Mode.")
    except (play.NoHintsLeft, play.AttemptClosed):
        return _error(409, "No more hints for this attempt.")
    return _respond(q, attempt, correct=False, hint=text)


@bp.post("/<slug>/reveal")
def reveal(slug: str):
    q = _question_or_404(slug)
    attempt = _attempt_or_404(q)
    try:
        result = play.reveal(attempt, utcnow())
    except play.NotAllowedInMode:
        return _error(403, "Show answer is not available in Incident Mode.")
    return _respond(q, attempt, correct=result.correct)


@bp.post("/<slug>/skip")
def skip(slug: str):
    q = _question_or_404(slug)
    attempt = _attempt_or_404(q)
    try:
        result = play.skip(attempt, utcnow())
    except play.NotAllowedInMode:
        return _error(403, "Skip is not available in Incident Mode.")
    return _respond(q, attempt, correct=result.correct)


@bp.post("/<slug>/escalate")
def escalate(slug: str):
    q = _question_or_404(slug)
    attempt = _attempt_or_404(q)
    try:
        result = play.escalate(attempt, utcnow())
    except play.NotAllowedInMode:
        return _error(403, "Escalate is only for Incident Mode.")
    return _respond(q, attempt, correct=result.correct)


def _suggestion_error(message: str, sum_ok: bool) -> str | None:
    if not sum_ok:
        return "That sum is not right. Please try again."
    if not message:
        return "Type your feedback first."
    if len(message) > MESSAGE_MAX:
        return f"Feedback is limited to {MESSAGE_MAX} characters."
    return None


@bp.post("/<slug>/suggestion")
@limiter.limit("30/hour", key_func=_user_key)
@limiter.limit("5/hour", key_func=_user_key, deduct_when=lambda response: g.get("suggestion_saved", False))
def suggestion(slug: str):
    q = _question_or_404(slug)
    attempt = _attempt_or_404(q)
    # Browsers send CRLF, which would count twice against the limit; PostgreSQL rejects NUL.
    message = request.form.get("message", "").replace("\r\n", "\n").replace("\x00", "").strip()
    # The trap field is hidden from people. A bot that fills it is told all went well.
    if not request.form.get("website"):
        error = _suggestion_error(message, captcha.check_sum(q.slug, request.form.get("sum", "")))
        if error:
            if _wants_json():
                return jsonify(error=error, sum_question=captcha.new_sum(q.slug)), 422
            return _page(q, attempt, suggest_error=error, suggest_message=message), 422
        db.session.add(Suggestion(question_id=q.id, mode=attempt.mode, message=message))
        db.session.commit()
        g.suggestion_saved = True
    if _wants_json():
        return jsonify(sent=True)
    return redirect(url_for(".question", slug=q.slug, mode=attempt.mode, attempt=attempt.id, sent=1,
                            _anchor="suggest"), 303)
