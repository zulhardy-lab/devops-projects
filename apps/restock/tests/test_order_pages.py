import re

import pytest
from sqlalchemy import func, select

from restock.extensions import db
from restock.models import AuditEntry, Product, PurchaseOrder, StockMovement
from restock.services import audit
from restock.services.mailer import MailError
from restock.services.seed import seed_demo_data
from restock.services.stock import open_product_ids, product_status
from tests.helpers import make_draft, make_product, make_supplier


@pytest.fixture
def sent_emails(monkeypatch):
    sent = []
    monkeypatch.setattr("restock.services.mailer.deliver", sent.append)
    return sent


def _draft(session, quantity=20, **supplier_overrides):
    supplier = make_supplier(session, **supplier_overrides)
    product = make_product(session, supplier, stock=1, reorder_point=5)
    po = make_draft(session, supplier, [(product, quantity)])
    session.commit()
    return po.id


def _status(session, po_id):
    session.expire_all()
    return db.session.get(PurchaseOrder, po_id).status


def _flashes(client):
    with client.session_transaction() as sess:
        return [message for _, message in sess.get("_flashes", [])]


def test_full_demo_flow(logged_in, db_session, sent_emails):
    seed_demo_data()
    db_session.commit()

    assert logged_in.post("/demo/simulate").status_code == 302
    assert logged_in.post("/check").status_code == 302

    page = logged_in.get("/orders?tab=waiting").get_data(as_text=True)
    ids = [int(i) for i in re.findall(r'href="/orders/(\d+)"', page)]
    assert ids, "the simulated day should leave at least one draft"
    po = db_session.get(PurchaseOrder, ids[0])
    products = [line.product for line in po.lines]
    assert logged_in.get(f"/orders/{ids[0]}").status_code == 200

    assert logged_in.post(f"/orders/{ids[0]}/approve").status_code == 302
    assert len(sent_emails) == 1
    detail = logged_in.get(f"/orders/{ids[0]}").get_data(as_text=True)
    assert "Mark received" in detail
    assert sent_emails[0].subject in detail or po.supplier.name in detail
    assert ids[0] in [int(i) for i in re.findall(r'href="/orders/(\d+)"', logged_in.get("/orders?tab=sent").get_data(as_text=True))]

    assert logged_in.post(f"/orders/{ids[0]}/receive").status_code == 302
    db_session.expire_all()
    assert _status(db_session, ids[0]) == "received"
    on_order = open_product_ids()
    for product in products:
        product = db_session.get(Product, product.id)
        assert product_status(product, product.id in on_order) == "ok"


def test_send_failed_shows_retry(logged_in, db_session, monkeypatch):
    po_id = _draft(db_session)

    def fail(email):
        raise MailError("Could not reach the mail server (refused)")

    monkeypatch.setattr("restock.services.mailer.deliver", fail)
    logged_in.post(f"/orders/{po_id}/approve")
    html = logged_in.get(f"/orders/{po_id}").get_data(as_text=True)
    assert "Could not reach the mail server" in html
    assert "Retry" in html
    assert "Approve" not in html
    assert po_id in [int(i) for i in re.findall(r'href="/orders/(\d+)"', logged_in.get("/orders?tab=sent").get_data(as_text=True))]

    sent = []
    monkeypatch.setattr("restock.services.mailer.deliver", sent.append)
    logged_in.post(f"/orders/{po_id}/retry")
    assert len(sent) == 1
    assert _status(db_session, po_id) == "sent"


def test_stale_tab_gets_a_message_not_an_error(logged_in, db_session, sent_emails):
    po_id = _draft(db_session)
    logged_in.post(f"/orders/{po_id}/approve")
    assert len(sent_emails) == 1

    again = logged_in.post(f"/orders/{po_id}/approve")
    assert again.status_code == 302
    assert any("already sent" in m for m in _flashes(logged_in))
    logged_in.get("/orders")  # consume

    reject = logged_in.post(f"/orders/{po_id}/reject", data={"reason": "too late"})
    assert reject.status_code == 302
    assert any("already sent" in m for m in _flashes(logged_in))
    logged_in.get("/orders")

    line_id = db_session.get(PurchaseOrder, po_id).lines[0].id
    edit = logged_in.post(f"/orders/{po_id}/quantities", data={f"q{line_id}": "5"})
    assert edit.status_code == 302
    assert any("already sent" in m for m in _flashes(logged_in))
    logged_in.get("/orders")

    retry = logged_in.post(f"/orders/{po_id}/retry")
    assert retry.status_code == 302
    assert any("sent" in m for m in _flashes(logged_in))
    assert len(sent_emails) == 1
    assert db_session.get(PurchaseOrder, po_id).lines[0].quantity == 20


def test_receive_twice_and_receive_a_draft(logged_in, db_session, sent_emails):
    po_id = _draft(db_session)
    assert logged_in.post(f"/orders/{po_id}/receive").status_code == 302
    assert _flashes(logged_in)
    assert _status(db_session, po_id) == "draft"
    logged_in.post(f"/orders/{po_id}/approve")
    logged_in.post(f"/orders/{po_id}/receive")
    stock = db_session.get(Product, 1).stock
    logged_in.post(f"/orders/{po_id}/receive")
    assert any("already received" in m for m in _flashes(logged_in))
    db_session.expire_all()
    assert db_session.get(Product, 1).stock == stock


def test_edit_quantities_and_reject(logged_in, db_session):
    supplier = make_supplier(db_session)
    a = make_product(db_session, supplier, sku="A-1", stock=1)
    b = make_product(db_session, supplier, sku="B-1", stock=1)
    po = make_draft(db_session, supplier, [(a, 10), (b, 10)])
    db_session.commit()
    ids = {line.product.sku: line.id for line in po.lines}
    po_id = po.id

    logged_in.post(f"/orders/{po_id}/quantities", data={f"q{ids['A-1']}": "30", f"q{ids['B-1']}": "0"})
    db_session.expire_all()
    po = db_session.get(PurchaseOrder, po_id)
    assert [(l.product.sku, l.quantity) for l in po.lines] == [("A-1", 30)]

    line_id = po.lines[0].id
    logged_in.post(f"/orders/{po_id}/quantities", data={f"q{line_id}": "abc"})
    assert any("whole number" in m for m in _flashes(logged_in))
    logged_in.get("/orders")
    logged_in.post(f"/orders/{po_id}/quantities", data={f"q{line_id}": "-4"})
    assert any("whole number" in m for m in _flashes(logged_in))
    db_session.expire_all()
    assert db_session.get(PurchaseOrder, po_id).lines[0].quantity == 30

    logged_in.post(f"/orders/{po_id}/reject", data={"reason": "  "})
    assert _status(db_session, po_id) == "draft"
    logged_in.post(f"/orders/{po_id}/reject", data={"reason": "x" * 500})
    assert _status(db_session, po_id) == "draft"
    logged_in.post(f"/orders/{po_id}/reject", data={"reason": "Supplier closed"})
    assert _status(db_session, po_id) == "rejected"
    html = logged_in.get("/orders?tab=rejected").get_data(as_text=True)
    assert f"/orders/{po_id}" in html and "Supplier closed" in html


def test_detail_shows_expected_delivery_and_escapes_email(logged_in, db_session, sent_emails):
    po_id = _draft(db_session, name="Kopi <b>Co</b>", lead_time_days=3)
    logged_in.post(f"/orders/{po_id}/approve")
    db_session.expire_all()
    po = db_session.get(PurchaseOrder, po_id)
    html = logged_in.get(f"/orders/{po_id}").get_data(as_text=True)
    assert "Expected delivery" in html
    assert "<b>Co</b>" not in html
    assert "&lt;b&gt;Co&lt;/b&gt;" in html
    assert po.number in html
    assert "S$250.00" in html


def test_waiting_banner_links_to_orders_and_has_buttons(logged_in, db_session):
    _draft(db_session)
    html = logged_in.get("/").get_data(as_text=True)
    assert 'href="/orders?tab=waiting"' in html
    assert 'action="/check"' in html
    assert 'action="/demo/simulate"' in html


def test_run_check_when_locked(logged_in, db_session, monkeypatch):
    monkeypatch.setattr("restock.blueprints.orders.routes.run_check_now", lambda actor: None)
    logged_in.post("/check")
    assert "A check is already running, try again in a moment." in _flashes(logged_in)


def test_reset_needs_confirmation(logged_in, db_session):
    seed_demo_data()
    db_session.commit()
    count = db_session.scalar(select(func.count()).select_from(Product))
    history = db_session.scalar(select(func.count()).select_from(StockMovement))
    response = logged_in.post("/demo/reset", data={})
    assert response.status_code == 302
    assert any("confirm" in m.lower() for m in _flashes(logged_in))
    assert db_session.scalar(select(func.count()).select_from(Product)) == count

    logged_in.post("/demo/simulate")
    assert db_session.scalar(select(func.count()).select_from(StockMovement)) > history
    logged_in.post("/demo/reset", data={"confirm": "y"})
    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(StockMovement)) == history
    assert db_session.scalar(select(func.count()).select_from(Product)) == count
    assert db_session.scalar(select(AuditEntry).where(AuditEntry.action == "demo.reset")) is not None


def test_reset_when_check_is_running(logged_in, monkeypatch):
    monkeypatch.setattr("restock.blueprints.demo.routes.reset_demo_data", lambda actor: False)
    logged_in.post("/demo/reset", data={"confirm": "y"})
    assert any("check is running" in m.lower() for m in _flashes(logged_in))


def test_demo_page_links_to_mailpit(logged_in):
    assert 'href="/mailpit"' in logged_in.get("/demo").get_data(as_text=True)


def test_audit_page_newest_first(logged_in, db_session):
    for i in range(205):
        audit.record("manager", "stock.sale", target=f"SKU-{i:03d}", details="<script>x</script>")
    db_session.commit()
    html = logged_in.get("/audit").get_data(as_text=True)
    assert html.index("SKU-204") < html.index("SKU-203")
    assert "SKU-005" in html and "SKU-004" not in html
    assert "<script>x</script>" not in html


def test_every_page_needs_login(client, db_session):
    po_id = _draft(db_session)
    for path in ("/orders", "/orders?tab=sent", f"/orders/{po_id}", "/audit", "/demo"):
        response = client.get(path)
        assert response.status_code == 302 and "/login" in response.headers["Location"], path
    for path in ("/check", "/demo/simulate", "/demo/reset", f"/orders/{po_id}/approve"):
        response = client.post(path)
        assert response.status_code == 302 and "/login" in response.headers["Location"], path


def test_reset_blocked_by_another_change_is_a_message(logged_in, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def busy(actor):
        raise OperationalError("DELETE FROM products", {}, Exception("deadlock detected"))

    monkeypatch.setattr("restock.blueprints.demo.routes.reset_demo_data", busy)
    response = logged_in.post("/demo/reset", data={"confirm": "y"})
    assert response.status_code == 302
    assert "Another change was in progress; try again." in _flashes(logged_in)


def test_orders_list_uses_chips_and_pill_tabs(logged_in, db_session):
    _draft(db_session)
    html = logged_in.get("/orders").get_data(as_text=True)
    assert 'class="chip chip-draft">Waiting<' in html
    tabs = html[html.index('class="tabs"'):].split("</nav>", 1)[0]
    for key in ("waiting", "sent", "received", "rejected"):
        assert f'href="/orders?tab={key}"' in tabs
    assert re.search(r'<a [^>]*href="/orders\?tab=waiting"[^>]*aria-current="page"', tabs)
    assert tabs.count('aria-current="page"') == 1


def test_order_detail_toolbar(logged_in, db_session):
    po_id = _draft(db_session)
    html = logged_in.get(f"/orders/{po_id}").get_data(as_text=True)
    toolbar = html[html.index('class="order-toolbar"'):].split("</section>", 1)[0]
    assert "Approve and send" in toolbar and "Reject" in toolbar
    assert '<dl class="order-facts">' in html
    assert 'class="chip chip-draft"' in html
