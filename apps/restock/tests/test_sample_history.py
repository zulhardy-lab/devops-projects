"""The 13 weeks of orders and waste that come with the demo shop."""
from collections import defaultdict
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from restock.models import AuditEntry, Product, PurchaseOrder, StockMovement
from restock.services import seed
from restock.services.periods import local_day
from restock.services.spending import breakdown, summary
from restock.services.stock import open_product_ids

TODAY = date(2026, 12, 19)


def _seed(session, today=TODAY):
    assert seed.seed_demo_data(today) is True
    session.commit()
    session.expire_all()  # read back what the database holds


def _check_orders(session, today):
    orders = session.scalars(select(PurchaseOrder).order_by(PurchaseOrder.id)).all()
    per_supplier = defaultdict(int)
    for po in orders:
        per_supplier[po.supplier.name] += 1
        assert (po.status, po.created_by, po.email_text) == ("received", "system", None)
        assert po.created_at < po.sent_at < po.received_at
        assert len(po.lines) == len(po.supplier.products)
    assert list(per_supplier.values()) == [13] * 4
    created = [po.created_at for po in orders]
    assert created == sorted(created)  # order numbers follow the dates
    assert max(local_day(po.received_at) for po in orders) == today - timedelta(days=1)
    assert open_product_ids() == set()
    assert session.scalar(select(func.count()).select_from(AuditEntry)) == 0


def _check_ledger(session, today):
    starting = {row[1]: row[4] for row in seed.PRODUCTS}
    ordered, received = defaultdict(int), defaultdict(int)
    for po in session.scalars(select(PurchaseOrder)):
        for line in po.lines:
            ordered[line.product.sku, po.number] += line.quantity
    by_product = defaultdict(list)
    query = select(StockMovement).order_by(StockMovement.created_at, StockMovement.id)
    for movement in session.scalars(query):
        by_product[movement.product.sku].append(movement)
        assert movement.actor == "system"
        assert local_day(movement.created_at) < today
        if movement.reason == "received":
            received[movement.product.sku, movement.note] += movement.change
    assert received == ordered
    for product in session.scalars(select(Product)):
        stock = product.stock
        assert stock == starting[product.sku]
        for movement in by_product[product.sku]:
            assert movement.change != 0
            stock += movement.change
            assert movement.stock_after == stock >= 0
        assert stock == product.stock


def test_thirteen_weeks_of_received_orders(db_session):
    _seed(db_session)
    _check_orders(db_session, TODAY)


def test_ledger_adds_up_to_the_starting_stock(db_session):
    _seed(db_session)
    _check_ledger(db_session, TODAY)


def test_figures_look_like_a_cafe(db_session):
    _seed(db_session)
    result = breakdown("quarter", TODAY)
    assert 7000 < result.total / 13 < 10000
    assert 1 < result.waste_share < 3
    assert len(result.reasons) == 4
    assert any(row.on_time < row.orders for row in result.suppliers)
    figures = summary(TODAY)
    assert figures.today == 0 and figures.week > 0 and figures.month_change is not None
    for key in ("week", "month"):
        assert breakdown(key, TODAY).wasted > 0


@pytest.mark.parametrize("today", [date(2026, 12, 14), date(2026, 12, 20), date(2027, 1, 1), date(2028, 3, 1)])
def test_works_on_any_day(db_session, today):
    _seed(db_session, today)
    _check_orders(db_session, today)
    _check_ledger(db_session, today)


def test_same_history_every_time(db_session):
    def history():
        rows = db_session.scalars(select(StockMovement).order_by(StockMovement.id))
        return [(m.created_at, m.product.sku, m.change, m.reason, m.waste_reason) for m in rows]

    _seed(db_session)
    first = history()
    seed._clear_shop()
    _seed(db_session)
    assert len(first) > 800
    assert history() == first


def test_seeds_up_to_yesterday_by_default(db_session, monkeypatch):
    monkeypatch.setattr(seed, "local_today", lambda: date(2026, 6, 10))
    assert seed.seed_demo_data() is True
    _check_orders(db_session, date(2026, 6, 10))
