import re
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

from flask import current_app, flash, redirect, render_template, request, url_for
from sqlalchemy import select

from restock.blueprints.orders import bp
from restock.extensions import db
from restock.models import PurchaseOrder
from restock.services import orders as order_service
from restock.services.checker import run_check_now
from restock.services.mailer import format_date
from restock.services.orders import MAX_LINE_QUANTITY, MAX_REASON_LENGTH, OrderError

TABS = {
    "waiting": ("Waiting approval", ("draft",)),
    "sent": ("Sent", ("sent", "send_failed")),
    "received": ("Received", ("received",)),
    "rejected": ("Rejected", ("rejected",)),
}


@bp.get("/orders")
def index():
    tab = request.args.get("tab", "waiting")
    if tab not in TABS:
        tab = "waiting"
    orders = db.session.scalars(
        select(PurchaseOrder).where(PurchaseOrder.status.in_(TABS[tab][1])).order_by(PurchaseOrder.id.desc())
    ).all()
    return render_template("orders/index.html", orders=orders, tab=tab, tabs=TABS)


def _expected_delivery(po: PurchaseOrder) -> str | None:
    if po.sent_at is None:
        return None
    sent = po.sent_at if po.sent_at.tzinfo else po.sent_at.replace(tzinfo=timezone.utc)
    local = sent.astimezone(ZoneInfo(current_app.config["DISPLAY_TIMEZONE"]))
    return format_date(local.date() + timedelta(days=po.supplier.lead_time_days))


@bp.get("/orders/<int:id>")
def detail(id: int):
    po = db.get_or_404(PurchaseOrder, id)
    return render_template(
        "orders/detail.html", po=po, expected=_expected_delivery(po),
        max_quantity=MAX_LINE_QUANTITY, max_reason=MAX_REASON_LENGTH,
    )


def _stale(status: str) -> str:
    if status == "draft":
        return "This order is still waiting for approval."
    if status == "send_failed":
        return "This order could not be sent; use Retry."
    return f"This order was already {status}."


def _act(id: int, action, ok: str):
    """Runs an order action that returns the order unchanged when it is stale: no change in status means the
    order had already moved on, so the page shows its current state instead of a success message."""
    before = db.get_or_404(PurchaseOrder, id).status
    db.session.rollback()  # end the read; the action takes its own row lock
    try:
        po = action(id)
    except OrderError as error:
        flash(str(error), "warning")
    else:
        if po.status == before:
            flash(_stale(po.status), "warning")
        elif po.status == "send_failed":
            flash(f"{po.number} could not be sent: {po.send_error}", "warning")
        else:
            flash(ok.format(number=po.number), "success")
    return redirect(url_for("orders.detail", id=id))


@bp.post("/orders/<int:id>/approve")
def approve(id: int):
    return _act(id, order_service.approve_and_send, "{number} approved and sent.")


@bp.post("/orders/<int:id>/retry")
def retry(id: int):
    return _act(id, order_service.retry_send, "{number} sent.")


@bp.post("/orders/<int:id>/receive")
def receive(id: int):
    return _act(id, order_service.mark_received, "{number} received; stock updated.")


@bp.post("/orders/<int:id>/reject")
def reject(id: int):
    try:
        po = order_service.reject(id, request.form.get("reason", ""))
    except OrderError as error:
        flash(str(error), "warning")
    else:
        flash(f"{po.number} rejected.", "success")
    return redirect(url_for("orders.detail", id=id))


@bp.post("/orders/<int:id>/quantities")
def quantities(id: int):
    po = db.get_or_404(PurchaseOrder, id)
    wanted: dict[int, int] = {}
    for line in po.lines:
        raw = request.form.get(f"q{line.id}")
        if raw is None:
            continue
        raw = raw.strip()
        if not re.fullmatch(r"\d{1,6}", raw) or int(raw) > MAX_LINE_QUANTITY:
            flash(f"Quantity must be a whole number 0\u2013{MAX_LINE_QUANTITY}. Nothing was changed.", "warning")
            return redirect(url_for("orders.detail", id=id))
        wanted[line.id] = int(raw)
    db.session.rollback()
    try:
        order_service.update_quantities(id, wanted)
    except OrderError as error:
        flash(str(error), "warning")
    else:
        flash("Quantities saved.", "success")
    return redirect(url_for("orders.detail", id=id))


@bp.post("/check")
def run_check():
    result = run_check_now("manager")  # first: it waits for the check lock inside a transaction
    if result is None:
        flash("A check is already running, try again in a moment.", "warning")
    else:
        flash(f"Check done: {result.summary}.", "success")
    return redirect(url_for("stock.index"))
