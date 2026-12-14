from flask import Blueprint

bp = Blueprint("demo", __name__, url_prefix="/demo")

from restock.blueprints.demo import routes  # noqa: E402,F401
