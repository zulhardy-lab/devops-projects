from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from flask import current_app, g, redirect, render_template, url_for

from linux_quiz.blueprints.dashboard import bp
from linux_quiz.extensions import db
from linux_quiz.models import Attempt
from linux_quiz.models._types import utcnow
from linux_quiz.services import progress, recommendations, scoring
from linux_quiz.services.play_view import DIFFICULTY_TONES, RESULT_TITLES
from linux_quiz.services.streaks import today_in

RECENT_ACTIVITY = 3


def _visitor_user():
    visitor = g.get("visitor")
    return visitor.user if visitor else None


def _resets_in(tz_name: str) -> str:
    now = utcnow().astimezone(ZoneInfo(tz_name))
    midnight = datetime.combine(now.date() + timedelta(days=1), time(0), tzinfo=now.tzinfo)
    minutes = int((midnight - now).total_seconds() // 60)
    return f"{minutes // 60}h {minutes % 60}m"


@bp.get("/")
def index():
    user = _visitor_user()
    summary = progress.summary(user)
    categories = progress.category_performance(user)
    recommended = recommendations.recommend_next(user)
    tz = current_app.config["STREAK_TIMEZONE"]
    recent = []
    if user is not None:
        recent = (db.session.query(Attempt)
                  .filter(Attempt.user_id == user.id, Attempt.status.notin_(("open", "abandoned")))
                  .order_by(Attempt.finished_at.desc(), Attempt.id.desc()).limit(RECENT_ACTIVITY).all())
    nxt = summary.next_rank
    return render_template(
        "dashboard/index.html",
        summary=summary,
        categories=categories,
        weakest=min((c for c in categories if c.attempted), key=lambda c: c.mastery_pct, default=None),
        strong=[c for c in categories if c.label == "strong"],
        weak=[c for c in categories if c.label == "weak"],
        recommended=recommended,
        max_points=scoring.max_points,
        tones=DIFFICULTY_TONES,
        daily=recommendations.daily_challenge(today_in(tz, utcnow())),
        daily_resets_in=_resets_in(tz),
        recent=recent,
        result_titles=RESULT_TITLES,
        active_questions=sum(d.total for d in progress.difficulty_performance(None)),
        score_pct=progress.pct(summary.total_score, nxt.min_score) if nxt else 100,
        solved_pct=progress.pct(summary.completed, nxt.min_solved) if nxt else 100,
    )


def _play_recommended(mode: str):
    question = recommendations.recommend_next(_visitor_user())
    if question is None:
        return redirect(url_for("bank.index"))
    return redirect(url_for("play.question", slug=question.slug, mode=mode))


@bp.get("/study")
def study():
    return _play_recommended("study")


@bp.get("/incident")
def incident():
    return _play_recommended("incident")
