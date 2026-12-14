"""Order actions. Each one locks the order row first, so a concurrent check or a second click waits and
then sees the committed state, and each commits at the end."""
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import current_app
from sqlalchemy import select

from restock.extensions import db
from restock.models import PurchaseOrder
from restock.models._types import utcnow
from restock.services import mailer
from restock.services.audit import record
from restock.services.mailer import MailError
from restock.services.stock import apply_change, lock_products

MAX_LINE_QUANTITY = 100_000
MAX_REASON_LENGTH = 200


class OrderError(ValueError):
    pass


def _lock(po_id: int) -> PurchaseOrder:
    query = select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update().execution_options(populate_existing=True)
    po = db.session.execute(query).scalar_one_or_none()
    if po is None:
        raise OrderError("Order not found")
    return po


def _already(po: PurchaseOrder) -> OrderError:
    return OrderError(f"This order was already {po.status.replace('_', ' ')}.")


def _today():
    return datetime.now(ZoneInfo(current_app.config["DISPLAY_TIMEZONE"])).date()


def _fail_if_not_draft(po: PurchaseOrder) -> None:
    if po.status != "draft":
        db.session.rollback()  # release the row lock
        raise _already(po)


def update_quantities(po_id: int, quantities: dict[int, int], actor: str = "manager") -> PurchaseOrder:
    """Keys are line ids; 0 removes the line. Line ids that are not on this order are ignored."""
    po = _lock(po_id)
    _fail_if_not_draft(po)
    for quantity in quantities.values():
        if not 0 <= quantity <= MAX_LINE_QUANTITY:
            db.session.rollback()
            raise OrderError(f"Quantity must be a whole number 0\u2013{MAX_LINE_QUANTITY}.")
    changes = []
    for line in list(po.lines):
        if line.id in quantities and quantities[line.id] != line.quantity:
            new = quantities[line.id]
            changes.append(f"{line.product.sku} {line.quantity}->{new}")
            if new == 0:
                po.lines.remove(line)
            else:
                line.quantity = new
    if changes:
        record(actor, "po.quantities_changed", po.number, ", ".join(changes))
    db.session.commit()
    return po


def _send(po: PurchaseOrder, actor: str, deliver) -> None:
    email = mailer.render_po_email(po, _today())
    po.email_text = email.text
    try:
        deliver(email)
    except MailError as exc:
        po.status = "send_failed"
        po.send_error = str(exc)[:300]
        record(actor, "po.send_failed", po.number, po.send_error)
    else:
        po.status = "sent"
        po.sent_at = utcnow()
        po.send_error = None
        record(actor, "po.sent", po.number, f"to {email.to}")


def approve_and_send(po_id: int, actor: str = "manager", deliver=None) -> PurchaseOrder:
    deliver = deliver or mailer.deliver
    po = _lock(po_id)
    if po.status != "draft":
        db.session.rollback()
        return po
    if not po.lines:
        db.session.rollback()
        raise OrderError("This order has no lines to send.")
    record(actor, "po.approved", po.number)
    _send(po, actor, deliver)
    db.session.commit()
    return po


def retry_send(po_id: int, actor: str = "manager", deliver=None) -> PurchaseOrder:
    deliver = deliver or mailer.deliver
    po = _lock(po_id)
    if po.status != "send_failed":
        db.session.rollback()
        return po
    _send(po, actor, deliver)
    db.session.commit()
    return po


def reject(po_id: int, reason: str, actor: str = "manager") -> PurchaseOrder:
    po = _lock(po_id)
    _fail_if_not_draft(po)
    reason = (reason or "").strip()
    if not 1 <= len(reason) <= MAX_REASON_LENGTH:
        db.session.rollback()
        raise OrderError(f"Give a reason of 1\u2013{MAX_REASON_LENGTH} characters.")
    po.status = "rejected"
    po.rejected_at = utcnow()
    po.reject_reason = reason
    record(actor, "po.rejected", po.number, reason)
    db.session.commit()
    return po


def mark_received(po_id: int, actor: str = "manager") -> PurchaseOrder:
    po = _lock(po_id)
    if po.status == "received":
        db.session.rollback()
        return po
    if po.status != "sent":
        db.session.rollback()
        raise OrderError("Only a sent order can be received.")
    products = lock_products(line.product_id for line in po.lines)  # after the order: always order, then products
    for line in po.lines:
        apply_change(products[line.product_id], line.quantity, "received", actor, po.number)
    po.status = "received"
    po.received_at = utcnow()
    record(actor, "po.received", po.number)
    db.session.commit()
    return po
