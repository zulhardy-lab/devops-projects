import random

from flask import flash, redirect, render_template, request, url_for

from restock.blueprints.demo import bp
from restock.extensions import db
from restock.services.seed import reset_demo_data
from restock.services.stock import simulate_day


@bp.get("")
def index():
    return render_template("demo/index.html")


@bp.post("/simulate")
def simulate():
    movements = simulate_day(random.Random())
    db.session.commit()
    flash(f"A day of sales: {len(movements)} products sold.", "success")
    return redirect(url_for("stock.index"))


@bp.post("/reset")
def reset():
    if not request.form.get("confirm"):
        flash("Tick the box to confirm the reset. Nothing was deleted.", "warning")
    elif reset_demo_data("manager"):
        flash("Demo data restored.", "success")
    else:
        flash("A stock check is running. Try again in a moment.", "warning")
    return redirect(url_for("demo.index"))
