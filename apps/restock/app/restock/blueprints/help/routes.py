from flask import render_template

from restock.blueprints.help import bp


@bp.get("")
def index():
    """How to use RestockR: a static guide, behind the login like every other page."""
    return render_template("help/index.html")
