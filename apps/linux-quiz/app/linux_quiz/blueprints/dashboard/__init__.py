from flask import Blueprint

bp = Blueprint("dashboard", __name__)

from linux_quiz.blueprints.dashboard import routes  # noqa: E402,F401
