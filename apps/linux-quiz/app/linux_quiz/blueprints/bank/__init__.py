from flask import Blueprint

bp = Blueprint("bank", __name__)

from linux_quiz.blueprints.bank import routes  # noqa: E402,F401
