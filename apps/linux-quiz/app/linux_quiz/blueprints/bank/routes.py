from flask import g, render_template, request, url_for

from linux_quiz.blueprints.bank import bp
from linux_quiz.extensions import db
from linux_quiz.models import Category, Question
from linux_quiz.models._types import DIFFICULTIES
from linux_quiz.services import scoring
from linux_quiz.services.play_view import DIFFICULTY_TONES
from linux_quiz.services.progress import best_results

STATUSES = ("new", "solved", "failed", "skipped")
_COUNTS_TO_STATUS = {"completed": "solved", "failed": "failed", "skipped": "skipped"}


@bp.get("/questions")
def index():
    visitor = g.get("visitor")
    best = {q.id: p for p, q in best_results(visitor.user if visitor else None)}
    categories = db.session.query(Category).order_by(Category.sort_order).all()
    # Unknown filter values are ignored rather than rejected.
    category = request.args.get("category") if request.args.get("category") in {c.slug for c in categories} else ""
    difficulty = request.args.get("difficulty") if request.args.get("difficulty") in DIFFICULTIES else ""
    status = request.args.get("status") if request.args.get("status") in STATUSES else ""

    order = {c.id: c.sort_order for c in categories}
    rank = {d: i for i, d in enumerate(DIFFICULTIES)}
    questions = sorted(db.session.query(Question).filter_by(is_active=True).all(),
                       key=lambda q: (order.get(q.category_id, 0), rank[q.difficulty], q.slug))
    counts = {d: sum(1 for q in questions if q.difficulty == d) for d in DIFFICULTIES}
    rows = []
    for q in questions:
        progress = best.get(q.id)
        row_status = _COUNTS_TO_STATUS.get(scoring.counts_as(progress.best_status), "new") if progress else "new"
        if (category and q.category.slug != category) or (difficulty and q.difficulty != difficulty) \
                or (status and row_status != status):
            continue
        rows.append({"question": q, "status": row_status, "best": progress.best_points if progress else None})
    current = {"category": category, "difficulty": difficulty, "status": status}

    def filter_url(key: str, value: str) -> str:
        args = {**current, key: value}
        return url_for("bank.index", **{k: v for k, v in args.items() if v})

    return render_template("bank/index.html", rows=rows, filter_url=filter_url, categories=categories, difficulties=DIFFICULTIES,
                           statuses=STATUSES, category=category, difficulty=difficulty, status=status,
                           total=len(questions), counts=counts, tones=DIFFICULTY_TONES)
