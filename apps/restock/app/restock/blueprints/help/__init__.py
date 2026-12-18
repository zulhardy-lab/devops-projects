from flask import Blueprint

bp = Blueprint("help", __name__, url_prefix="/help")

from restock.blueprints.help import routes  # noqa: E402,F401
