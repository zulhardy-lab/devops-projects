"""How a learner is doing: per category, per difficulty, and the summary the pages share (plan Task 9).

Everything is computed from the learner's best result per question (question_progress), so retries never
inflate a number. A visitor without a users row gets zeros."""
from dataclasses import dataclass
from typing import Literal

from flask import current_app
from sqlalchemy import func

from linux_quiz.extensions import db
from linux_quiz.models import Attempt, Category, Question, QuestionProgress, User, UserStats
from linux_quiz.models._types import DIFFICULTIES, utcnow
from linux_quiz.services import scoring
from linux_quiz.services.ranks import Rank, next_rank, rank_for
from linux_quiz.services.streaks import DayStreak, current_day_streak, today_in

STRONG_AT, WEAK_BELOW, LABEL_MIN_ATTEMPTED = 70, 50, 3


@dataclass(frozen=True)
class CategoryPerf:
    slug: str
    name: str
    attempted: int
    solved: int
    failed: int
    avg_hints: float
    xp: int
    mastery_pct: int
    label: Literal["strong", "weak", ""]


@dataclass(frozen=True)
class DifficultyPerf:
    difficulty: str
    solved: int
    total: int
    attempted: int
    pct: int


@dataclass(frozen=True)
class Summary:
    total_score: int
    completed: int
    failed: int
    skipped: int
    day_streak: int
    longest_day_streak: int
    answer_streak: int
    longest_answer_streak: int
    no_hint_pct: int
    rank: Rank
    next_rank: Rank | None


def pct(part: float, whole: float) -> int:
    """Whole-number percentage, halves rounded up; 0 when there is nothing to divide by."""
    return int(100 * part / whole + 0.5) if whole else 0


def best_results(user: User | None) -> list[tuple[QuestionProgress, Question]]:
    if user is None:
        return []
    return (db.session.query(QuestionProgress, Question)
            .join(Question, Question.id == QuestionProgress.question_id)
            .filter(QuestionProgress.user_id == user.id, Question.is_active.is_(True))
            .all())


def _avg_hints_by_category(user: User | None) -> dict[int, float]:
    if user is None:
        return {}
    rows = (db.session.query(Question.category_id, func.avg(Attempt.hints_used))
            .join(Question, Question.id == Attempt.question_id)
            .filter(Attempt.user_id == user.id, Attempt.mode == "study",
                    Attempt.status.in_(("solved", "revealed", "failed", "skipped")))
            .group_by(Question.category_id).all())
    return {category_id: float(avg or 0) for category_id, avg in rows}


def category_performance(user: User | None) -> list[CategoryPerf]:
    by_category: dict[int, list[tuple[QuestionProgress, Question]]] = {}
    for progress, question in best_results(user):
        by_category.setdefault(question.category_id, []).append((progress, question))
    avg_hints = _avg_hints_by_category(user)
    result = []
    for category in db.session.query(Category).order_by(Category.sort_order):
        rows = by_category.get(category.id, [])
        possible = sum(scoring.max_points(q.difficulty, "study") for _, q in rows)
        earned = sum(min(p.best_points, scoring.max_points(q.difficulty, "study")) for p, q in rows)
        mastery = pct(earned, possible)
        label = ""
        if len(rows) >= LABEL_MIN_ATTEMPTED:
            label = "strong" if mastery >= STRONG_AT else "weak" if mastery < WEAK_BELOW else ""
        result.append(CategoryPerf(
            slug=category.slug, name=category.name, attempted=len(rows),
            solved=sum(1 for p, _ in rows if scoring.counts_as(p.best_status) == "completed"),
            failed=sum(1 for p, _ in rows if scoring.counts_as(p.best_status) == "failed"),
            avg_hints=round(avg_hints.get(category.id, 0.0), 1), xp=sum(p.best_points for p, _ in rows),
            mastery_pct=mastery, label=label))
    return result


def difficulty_performance(user: User | None) -> list[DifficultyPerf]:
    totals = dict(db.session.query(Question.difficulty, func.count(Question.id))
                  .filter(Question.is_active.is_(True)).group_by(Question.difficulty).all())
    rows = best_results(user)
    result = []
    for difficulty in DIFFICULTIES:
        mine = [p for p, q in rows if q.difficulty == difficulty]
        solved = sum(1 for p in mine if p.best_status == "solved")
        result.append(DifficultyPerf(difficulty=difficulty, solved=solved, total=totals.get(difficulty, 0),
                                     attempted=len(mine), pct=pct(solved, len(mine))))
    return result


def summary(user: User | None) -> Summary:
    stats = db.session.get(UserStats, user.id) if user is not None else None
    if stats is None:
        return Summary(0, 0, 0, 0, 0, 0, 0, 0, 0, rank_for(0, 0), next_rank(0, 0))
    today = today_in(current_app.config["STREAK_TIMEZONE"], utcnow())
    day_streak = current_day_streak(
        DayStreak(current=stats.day_streak, longest=stats.longest_day_streak, last_day=stats.last_active_day),
        today)
    solved = db.session.query(Attempt).filter_by(user_id=user.id, status="solved")
    no_hint = solved.filter(Attempt.hints_used == 0).count()
    return Summary(
        total_score=stats.total_score, completed=stats.completed, failed=stats.failed, skipped=stats.skipped,
        day_streak=day_streak, longest_day_streak=stats.longest_day_streak, answer_streak=stats.answer_streak,
        longest_answer_streak=stats.longest_answer_streak, no_hint_pct=pct(no_hint, solved.count()),
        rank=rank_for(stats.total_score, stats.completed), next_rank=next_rank(stats.total_score, stats.completed))
