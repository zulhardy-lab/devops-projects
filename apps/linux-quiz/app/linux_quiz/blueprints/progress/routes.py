from flask import g, render_template

from linux_quiz.blueprints.progress import bp
from linux_quiz.services import progress, recommendations


@bp.get("/progress")
def index():
    visitor = g.get("visitor")
    user = visitor.user if visitor else None
    return render_template("progress/index.html",
                           summary=progress.summary(user),
                           categories=progress.category_performance(user),
                           difficulties=progress.difficulty_performance(user),
                           path=recommendations.learning_path(user),
                           first_step=recommendations.recommend_next(user))
