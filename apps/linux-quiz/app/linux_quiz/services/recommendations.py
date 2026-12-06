"""What to play next, the learning path, and the daily challenge (plan Task 9)."""
import hashlib
from dataclasses import dataclass
from datetime import date

from sqlalchemy.exc import IntegrityError

from linux_quiz.extensions import db
from linux_quiz.models import Category, DailyChallenge, Question, User
from linux_quiz.models._types import DIFFICULTIES
from linux_quiz.services import scoring
from linux_quiz.services.progress import best_results, category_performance

_DIFFICULTY_ORDER = {d: i for i, d in enumerate(DIFFICULTIES)}


@dataclass(frozen=True)
class PathStep:
    category: Category
    remaining_by_difficulty: dict[str, int]
    failed_to_retry: int


def _active_questions() -> list[Question]:
    return db.session.query(Question).filter_by(is_active=True).order_by(Question.slug).all()


def _weakest(user: User | None) -> list[tuple[Category, list[Question], dict[int, str]]]:
    """Categories that still have unsolved questions, weakest first (lowest mastery, then display order),
    with those questions and the user's best status per question id."""
    best = {q.id: p.best_status for p, q in best_results(user)}
    unsolved: dict[int, list[Question]] = {}
    for question in _active_questions():
        if best.get(question.id) != "solved":
            unsolved.setdefault(question.category_id, []).append(question)
    mastery = {perf.slug: perf.mastery_pct for perf in category_performance(user)}
    categories = db.session.query(Category).order_by(Category.sort_order).all()
    ranked = sorted((c for c in categories if c.id in unsolved),
                    key=lambda c: (mastery.get(c.slug, 0), c.sort_order))
    return [(c, unsolved[c.id], best) for c in ranked]


def recommend_next(user: User | None) -> Question | None:
    """The weakest category that still has a never-attempted question, and its easiest one. When everything
    unsolved has been tried, the one tried longest ago, so skipping or failing never serves the same question
    twice in a row while another is waiting."""
    weakest = _weakest(user)
    if not weakest:
        return None
    for _, questions, best in weakest:
        fresh = [q for q in questions if q.id not in best]
        if fresh:
            return min(fresh, key=lambda q: (_DIFFICULTY_ORDER[q.difficulty], q.slug))
    last_tried = {q.id: p.last_attempted_at for p, q in best_results(user)}
    retries = [q for _, questions, _ in weakest for q in questions]
    return min(retries, key=lambda q: (last_tried.get(q.id) is not None, last_tried.get(q.id) or 0,
                                       _DIFFICULTY_ORDER[q.difficulty], q.slug))


def learning_path(user: User | None, n: int = 3) -> list[PathStep]:
    steps = []
    for category, questions, best in _weakest(user)[:n]:
        remaining = {d: sum(1 for q in questions if q.difficulty == d) for d in DIFFICULTIES}
        steps.append(PathStep(
            category=category,
            remaining_by_difficulty={d: count for d, count in remaining.items() if count},
            failed_to_retry=sum(1 for q in questions if scoring.counts_as(best.get(q.id, "")) == "failed")))
    return steps


def daily_challenge(day: date) -> Question | None:
    """The same question for everyone on `day`: picked from a hash of the date, stored on first use so that
    every pod agrees even if the question set changes later that day."""
    row = db.session.get(DailyChallenge, day)
    if row is None:
        questions = _active_questions()
        if not questions:
            return None
        index = int(hashlib.sha256(day.isoformat().encode()).hexdigest(), 16) % len(questions)
        db.session.add(DailyChallenge(day=day, question_id=questions[index].id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()  # another request stored today's pick first
        row = db.session.get(DailyChallenge, day)
    return db.session.get(Question, row.question_id)
