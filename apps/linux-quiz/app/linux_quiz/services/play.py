"""Playing a question (spec §7): starting or resuming an attempt, hints, submissions, and what finishing an
attempt does to the learner's progress. Each public function commits one transaction."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy.exc import IntegrityError

from linux_quiz.extensions import db
from linux_quiz.models import Attempt, Question, QuestionProgress, Submission, User
from linux_quiz.repositories import progress_repo, question_repo
from linux_quiz.services import scoring
from linux_quiz.services.answer_matcher import clean, match, normalize
from linux_quiz.services.streaks import AnswerStreak, DayStreak, record_attempt_end, record_solve_day, today_in

ABANDON_AFTER = timedelta(hours=24)
MAX_HINTS = 3


class PlayError(Exception):
    pass


class NotAllowedInMode(PlayError):
    """A Study Mode control used in Incident Mode."""


class HintsNotAllowed(NotAllowedInMode):
    pass


class NoHintsLeft(PlayError):
    pass


class AttemptClosed(PlayError):
    pass


class EmptyAnswer(PlayError):
    """Nothing left after normalising: not a guess, so not recorded."""


@dataclass(frozen=True)
class SubmitResult:
    correct: bool
    attempt: Attempt
    points_awarded: int
    normalized: str


def _aware(moment: datetime | None) -> datetime | None:
    # SQLite hands back naive datetimes; everything is stored in UTC.
    if moment is None or moment.tzinfo:
        return moment
    return moment.replace(tzinfo=timezone.utc)


def _stored(attempt: Attempt) -> SubmitResult:
    return SubmitResult(correct=attempt.status == "solved", attempt=attempt, points_awarded=attempt.points,
                        normalized="")


def start(user: User, question: Question, mode: str, now: datetime) -> Attempt:
    """Resume the open attempt for (user, question, mode), or begin one. Attempts left open for more than
    24 hours are closed as abandoned first (not counted anywhere)."""
    for stale in progress_repo.stale_open_attempts(user.id, now - ABANDON_AFTER):
        stale.status = "abandoned"
        stale.finished_at = now
    attempt = progress_repo.open_attempt(user.id, question.id, mode)
    if attempt is None:
        attempt = Attempt(user_id=user.id, question_id=question.id, mode=mode, status="open", started_at=now)
        if mode == "incident":
            attempt.deadline_at = now + timedelta(seconds=question.incident_time_limit_s)
        db.session.add(attempt)
        try:
            db.session.commit()
        except IntegrityError:
            # Two tabs opened the question at the same moment; the other request created the attempt.
            db.session.rollback()
            attempt = progress_repo.open_attempt(user.id, question.id, mode)
            if attempt is None:
                raise
        return attempt
    db.session.commit()
    return attempt


def request_hint(attempt: Attempt) -> str:
    if attempt.mode != "study":
        raise HintsNotAllowed()
    if attempt.status != "open":
        raise AttemptClosed()
    if attempt.hints_used >= MAX_HINTS:
        raise NoHintsLeft()
    attempt.hints_used += 1
    db.session.commit()
    return attempt.question.hints()[attempt.hints_used - 1]


def expire_if_due(attempt: Attempt, now: datetime) -> bool:
    """Close an open incident attempt whose deadline has passed as timed_out. The server's clock decides; the
    countdown in the browser is display only. Returns True if it closed the attempt now."""
    if attempt.mode != "incident" or attempt.status != "open" or attempt.deadline_at is None:
        return False
    if now <= _aware(attempt.deadline_at):
        return False
    return finish(attempt, "timed_out", now)


def submit(attempt: Attempt, raw: str, now: datetime) -> SubmitResult:
    expire_if_due(attempt, now)
    if attempt.status != "open":
        return _stored(attempt)
    if not normalize(raw):  # raises AnswerTooLong for over-long input
        raise EmptyAnswer()
    result = match(raw, question_repo.answer_specs(attempt.question), question_repo.aliases())
    db.session.add(Submission(attempt_id=attempt.id, raw=clean(raw), normalized=result.normalized[:400],
                              is_correct=result.matched is not None,
                              matched_answer_id=result.matched.id if result.matched else None, created_at=now))
    if result.matched is None:
        attempt.wrong_submissions += 1
        db.session.commit()
        return SubmitResult(correct=False, attempt=attempt, points_awarded=0, normalized=result.normalized)
    if not finish(attempt, "solved", now):
        return _stored(attempt)
    return SubmitResult(correct=True, attempt=attempt, points_awarded=attempt.points,
                        normalized=result.normalized)


def reveal(attempt: Attempt, now: datetime) -> SubmitResult:
    if attempt.mode != "study":
        raise NotAllowedInMode()
    if attempt.status == "open":
        finish(attempt, "revealed", now)
    return _stored(attempt)


def skip(attempt: Attempt, now: datetime) -> SubmitResult:
    if attempt.mode != "study":
        raise NotAllowedInMode()
    if attempt.status == "open":
        finish(attempt, "skipped" if attempt.wrong_submissions == 0 else "failed", now)
    return _stored(attempt)


def escalate(attempt: Attempt, now: datetime) -> SubmitResult:
    """Give up on an incident: failed, 0 XP."""
    if attempt.mode != "incident":
        raise NotAllowedInMode()
    if not expire_if_due(attempt, now) and attempt.status == "open":
        finish(attempt, "failed", now)
    return _stored(attempt)


def finish(attempt: Attempt, status: str, now: datetime) -> bool:
    """Close the attempt and update the best-score record and the user's running totals, in one transaction.

    The attempt is claimed with a conditional UPDATE (status still 'open'), which waits for and then loses to a
    concurrent request that closed it first (a double click, two tabs). The loser rolls back its own changes,
    reloads the attempt and returns False, so an attempt is counted exactly once."""
    claimed = (db.session.query(Attempt).filter(Attempt.id == attempt.id, Attempt.status == "open")
               .update({"status": status}, synchronize_session=False))
    if not claimed:
        db.session.rollback()
        db.session.refresh(attempt)
        return False
    question = attempt.question
    stats = progress_repo.stats_for_update(attempt.user_id)
    attempt.status = status
    attempt.finished_at = now
    attempt.points = scoring.attempt_points(status, attempt.hints_used, question.difficulty, attempt.mode)

    progress = progress_repo.question_progress(attempt.user_id, question.id)
    if progress is None:
        progress = QuestionProgress(user_id=attempt.user_id, question_id=question.id, best_points=0,
                                    best_status=status)
        db.session.add(progress)
        previous_best, previous_status = 0, None
    else:
        previous_best, previous_status = progress.best_points, progress.best_status
    attempt.score_delta = scoring.score_delta(previous_best, attempt.points)
    progress.best_points = max(previous_best, attempt.points)
    progress.best_status = scoring.better_status(previous_status, status)
    progress.last_attempted_at = now
    if status == "solved" and progress.first_completed_at is None:
        progress.first_completed_at = now
    db.session.flush()

    stats.total_score += attempt.score_delta
    counts = {"completed": 0, "failed": 0, "skipped": 0}
    for best in progress_repo.best_statuses(attempt.user_id):
        bucket = scoring.counts_as(best)
        if bucket:
            counts[bucket] += 1
    stats.completed, stats.failed, stats.skipped = counts["completed"], counts["failed"], counts["skipped"]
    if status == "solved":
        day = record_solve_day(
            DayStreak(current=stats.day_streak, longest=stats.longest_day_streak, last_day=stats.last_active_day),
            today_in(current_app.config["STREAK_TIMEZONE"], now))
        stats.day_streak, stats.longest_day_streak, stats.last_active_day = day.current, day.longest, day.last_day
    answers = record_attempt_end(
        AnswerStreak(current=stats.answer_streak, longest=stats.longest_answer_streak), status)
    stats.answer_streak, stats.longest_answer_streak = answers.current, answers.longest
    db.session.commit()
    return True
