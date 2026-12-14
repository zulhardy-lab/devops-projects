import re
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from restock.models import PoLine, Product, PurchaseOrder, Supplier


def _supplier(session, name="Kopico"):
    supplier = Supplier(name=name, email="orders@kopico.example", lead_time_days=2)
    session.add(supplier)
    session.flush()
    return supplier


def _product(session, supplier, sku="BEAN-1", **overrides):
    values = dict(sku=sku, name="Beans", unit="bag 1 kg", stock=5, reorder_point=3, reorder_qty=10,
                  unit_cost=Decimal("12.50"), daily_sales=2, supplier=supplier)
    values.update(overrides)
    product = Product(**values)
    session.add(product)
    session.flush()
    return product


def _order(session, supplier, **overrides):
    order = PurchaseOrder(supplier=supplier, status="draft", created_by="system", **overrides)
    session.add(order)
    session.flush()
    return order


def test_stock_cannot_go_negative(db_session):
    supplier = _supplier(db_session)
    with pytest.raises(IntegrityError):
        _product(db_session, supplier, stock=-1)


def test_sku_unique(db_session):
    supplier = _supplier(db_session)
    _product(db_session, supplier, sku="DUP")
    with pytest.raises(IntegrityError):
        _product(db_session, supplier, sku="DUP")


def test_po_line_product_unique(db_session):
    supplier = _supplier(db_session)
    product = _product(db_session, supplier)
    order = _order(db_session, supplier)
    db_session.add(PoLine(po_id=order.id, product_id=product.id, quantity=1, unit_cost=Decimal("1.00")))
    db_session.flush()
    db_session.add(PoLine(po_id=order.id, product_id=product.id, quantity=2, unit_cost=Decimal("1.00")))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_po_number_and_total(db_session):
    supplier = _supplier(db_session)
    beans = _product(db_session, supplier, sku="B", name="Beans")
    milk = _product(db_session, supplier, sku="M", name="Milk")
    order = _order(db_session, supplier)
    db_session.add_all([
        PoLine(po_id=order.id, product_id=beans.id, quantity=3, unit_cost=Decimal("12.50")),
        PoLine(po_id=order.id, product_id=milk.id, quantity=4, unit_cost=Decimal("2.25")),
    ])
    db_session.flush()
    db_session.refresh(order)
    assert re.fullmatch(rf"PO-20\d\d-{order.id:04d}", order.number)
    assert order.total == Decimal("46.50")
    assert isinstance(order.total, Decimal)
    assert [line.product.name for line in order.lines] == ["Beans", "Milk"]


def test_po_number_uses_the_singapore_year(db_session):
    from datetime import datetime, timezone

    order = _order(db_session, _supplier(db_session))
    order.created_at = datetime(2026, 12, 31, 17, 0, tzinfo=timezone.utc)  # 1 Jan 2027, 01:00 in Singapore
    assert order.number == f"PO-2027-{order.id:04d}"
    order.created_at = datetime(2026, 12, 31, 17, 0)  # SQLite hands back naive UTC
    assert order.number == f"PO-2027-{order.id:04d}"
    order.created_at = datetime(2026, 12, 31, 15, 59, tzinfo=timezone.utc)
    assert order.number == f"PO-2026-{order.id:04d}"


def test_empty_order_total_is_zero(db_session):
    order = _order(db_session, _supplier(db_session))
    assert order.total == Decimal("0")


def test_status_must_be_known(db_session):
    supplier = _supplier(db_session)
    with pytest.raises(IntegrityError):
        _order(db_session, supplier).status = "approved"
        db_session.flush()


def test_reorder_qty_must_be_positive(db_session):
    supplier = _supplier(db_session)
    with pytest.raises(IntegrityError):
        _product(db_session, supplier, reorder_qty=0)
