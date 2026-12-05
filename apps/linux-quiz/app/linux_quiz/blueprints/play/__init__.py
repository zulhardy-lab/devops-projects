from flask import Blueprint

bp = Blueprint("play", __name__, url_prefix="/play")

from linux_quiz.blueprints.play import routes  # noqa: E402,F401
