from flask import Blueprint

bp = Blueprint("spending", __name__, url_prefix="/spending")

from restock.blueprints.spending import routes  # noqa: E402,F401
