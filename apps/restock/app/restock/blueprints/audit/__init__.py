from flask import Blueprint

bp = Blueprint("audit", __name__, url_prefix="/audit")

from restock.blueprints.audit import routes  # noqa: E402,F401
