from flask import render_template

from linux_quiz.blueprints.dashboard import bp


@bp.get("/")
def index():
    # The full dashboard (rank, metrics, recommendations) arrives with the progress pages.
    return render_template("dashboard/index.html")
