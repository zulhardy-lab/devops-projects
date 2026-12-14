from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from restock.extensions import db
from restock.models import AuditEntry, PurchaseOrder, StockMovement
from restock.services.mailer import MailError
from restock.services.orders import (
    OrderError, approve_and_send, mark_received, reject, retry_send, update_quantities)
from tests.helpers import make_draft, make_product, make_supplier


class Outbox:
    def __init__(self, error=None):
        self.emails = []
        self.error = error

    def __call__(self, email):
        if self.error:
            raise self.error
        self.emails.append(email)


def actions():
    return [e.action for e in db.session.scalars(select(AuditEntry).order_by(AuditEntry.id))]


@pytest.fixture
def draft(db_session):
    supplier = make_supplier(db_session)
    a = make_product(db_session, supplier, sku="A", stock=2)
    b = make_product(db_session, supplier, sku="B", stock=0)
    po = make_draft(db_session, supplier, [(a, 20), (b, 5)])
    db_session.commit()
    return po


def test_approve_sends_once(draft):
    outbox = Outbox()
    po = approve_and_send(draft.id, deliver=outbox)
    assert len(outbox.emails) == 1
    assert po.status == "sent" and po.sent_at is not None and po.send_error is None
    assert po.email_text == outbox.emails[0].text
    assert po.number in po.email_text
    assert actions() == ["po.approved", "po.sent"]


def test_double_approve_sends_once(draft):
    outbox = Outbox()
    approve_and_send(draft.id, deliver=outbox)
    again = approve_and_send(draft.id, deliver=outbox)
    assert len(outbox.emails) == 1
    assert again.status == "sent"
    assert actions() == ["po.approved", "po.sent"]


def test_send_failure_then_retry(draft):
    po = approve_and_send(draft.id, deliver=Outbox(MailError("Could not reach the mail server (down)")))
    assert po.status == "send_failed"
    assert po.send_error == "Could not reach the mail server (down)"
    assert po.sent_at is None
    assert actions() == ["po.approved", "po.send_failed"]

    outbox = Outbox()
    po = retry_send(draft.id, deliver=outbox)
    assert po.status == "sent" and po.send_error is None and po.sent_at is not None
    assert len(outbox.emails) == 1
    assert retry_send(draft.id, deliver=outbox).status == "sent"
    assert len(outbox.emails) == 1


def test_retry_failing_again_stays_failed(draft):
    approve_and_send(draft.id, deliver=Outbox(MailError("down")))
    po = retry_send(draft.id, deliver=Outbox(MailError("still down")))
    assert po.status == "send_failed" and po.send_error == "still down"


def test_cannot_approve_empty_draft(db_session):
    po = make_draft(db_session, make_supplier(db_session), [])
    db_session.commit()
    outbox = Outbox()
    with pytest.raises(OrderError):
        approve_and_send(po.id, deliver=outbox)
    assert outbox.emails == [] and po.status == "draft"


def test_missing_order(db_session):
    with pytest.raises(OrderError, match="Order not found"):
        approve_and_send(9999, deliver=Outbox())


def test_quantities_zero_removes_line(draft):
    first, second = draft.lines
    po = update_quantities(draft.id, {first.id: 0, second.id: 8})
    assert [(l.product.sku, l.quantity) for l in po.lines] == [(second.product.sku, 8)]
    assert actions() == ["po.quantities_changed"]


def test_quantities_ignore_unknown_lines_and_reject_bad_values(draft):
    line = draft.lines[0]
    with pytest.raises(OrderError):
        update_quantities(draft.id, {line.id: -1})
    with pytest.raises(OrderError):
        update_quantities(draft.id, {line.id: 100001})
    po = update_quantities(draft.id, {123456: 3})
    assert len(po.lines) == 2


def test_reject_needs_reason(draft):
    for bad in ("", "   ", "x" * 201):
        with pytest.raises(OrderError):
            reject(draft.id, bad)
    assert draft.status == "draft"
    po = reject(draft.id, " out of season ")
    assert po.status == "rejected" and po.reject_reason == "out of season" and po.rejected_at is not None
    assert actions() == ["po.rejected"]


def test_receive_adds_stock(draft):
    approve_and_send(draft.id, deliver=Outbox())
    stocks_before = {l.product.sku: l.product.stock for l in draft.lines}
    po = mark_received(draft.id)
    assert po.status == "received" and po.received_at is not None
    for line in po.lines:
        assert line.product.stock == stocks_before[line.product.sku] + line.quantity
    moves = list(db.session.scalars(select(StockMovement)))
    assert sorted((m.reason, m.change) for m in moves) == [("received", 5), ("received", 20)]
    assert actions()[-1] == "po.received"


def test_receive_needs_a_sent_order(draft):
    with pytest.raises(OrderError):
        mark_received(draft.id)


def test_stale_actions_change_nothing(draft):
    outbox = Outbox()
    approve_and_send(draft.id, deliver=outbox)
    audit_before = actions()

    po = approve_and_send(draft.id, deliver=outbox)
    assert po.status == "sent" and len(outbox.emails) == 1
    with pytest.raises(OrderError, match="already"):
        reject(draft.id, "too late")
    with pytest.raises(OrderError, match="already"):
        update_quantities(draft.id, {draft.lines[0].id: 1})
    assert actions() == audit_before

    mark_received(draft.id)
    stock = {l.product.sku: l.product.stock for l in draft.lines}
    again = mark_received(draft.id)
    assert again.status == "received"
    assert {l.product.sku: l.product.stock for l in draft.lines} == stock
    assert len(list(db.session.scalars(select(StockMovement)))) == 2


def test_lock_refreshes_an_order_already_loaded(draft):
    assert db.session.get(PurchaseOrder, draft.id).status == "draft"  # loaded, now stale
    with db.engine.begin() as connection:
        connection.execute(text("UPDATE purchase_orders SET status = 'sent' WHERE id = :id"), {"id": draft.id})
    outbox = Outbox()
    po = approve_and_send(draft.id, deliver=outbox)
    assert outbox.emails == []
    assert po.status == "sent"


def test_retry_uses_the_corrected_supplier_email(draft):
    approve_and_send(draft.id, deliver=Outbox(MailError("bad address")))
    draft.supplier.email = "fixed@kopico.example"
    db.session.commit()
    outbox = Outbox()
    po = retry_send(draft.id, deliver=outbox)
    assert po.status == "sent"
    assert outbox.emails[0].to == "fixed@kopico.example"
    assert po.email_text == outbox.emails[0].text


def test_receive_uses_the_current_stock(draft):
    approve_and_send(draft.id, deliver=Outbox())
    a = draft.lines[0].product
    assert a.stock == 2  # loaded, about to go stale
    with db.engine.begin() as connection:
        connection.execute(text("UPDATE products SET stock = 40 WHERE id = :id"), {"id": a.id})
    mark_received(draft.id)
    assert a.stock == 60
    move = db.session.scalars(select(StockMovement).where(StockMovement.product_id == a.id)).one()
    assert move.stock_after == 60


@pytest.mark.postgres
def test_concurrent_stock_writes_add_up(app):
    """Two simulated days and a delivery at the same moment: the ledger adds up to the stock."""
    import random
    import threading

    from restock.models import Product
    from restock.services.stock import simulate_day

    with app.app_context():
        supplier = make_supplier(db.session)
        product = make_product(db.session, supplier, sku="HOT", stock=1000, daily_sales=40)
        po = make_draft(db.session, supplier, [(product, 50)])
        po.status = "sent"
        db.session.commit()
        product_id, po_id = product.id, po.id
    barrier = threading.Barrier(3)
    errors = []

    def run(action):
        try:
            with app.app_context():
                db.session.get(Product, product_id)  # every worker starts from the same loaded value
                barrier.wait(timeout=10)
                action()
                db.session.commit()
                db.session.remove()
        except Exception as exc:  # surfaced by the assertion below
            errors.append(exc)

    actions_ = [lambda: simulate_day(random.Random(1)), lambda: simulate_day(random.Random(2)),
                lambda: mark_received(po_id)]
    threads = [threading.Thread(target=run, args=(a,)) for a in actions_]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert errors == []
    with app.app_context():
        moves = list(db.session.scalars(select(StockMovement).order_by(StockMovement.id)))
        assert len(moves) == 3
        final = db.session.get(Product, product_id).stock
        assert final == 1000 + sum(m.change for m in moves)
        running = 1000
        for m in moves:
            running += m.change
            assert m.stock_after == running
