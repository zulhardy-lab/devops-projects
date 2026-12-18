"""Small builders shared by the service tests."""
from datetime import datetime, timedelta
from decimal import Decimal

from restock.extensions import db
from restock.models import PoLine, Product, PurchaseOrder, Supplier


def make_supplier(session, name="Kopi Co", email="orders@kopico.example", lead_time_days=3) -> Supplier:
    supplier = Supplier(name=name, email=email, lead_time_days=lead_time_days)
    session.add(supplier)
    session.flush()
    return supplier


def make_product(session, supplier, sku="CB-1KG", stock=10, reorder_point=5, reorder_qty=20,
                 unit_cost=Decimal("12.50"), daily_sales=4, **overrides) -> Product:
    fields = dict(sku=sku, name=f"Product {sku}", unit="each", stock=stock, reorder_point=reorder_point,
                  reorder_qty=reorder_qty, unit_cost=unit_cost, daily_sales=daily_sales, supplier=supplier)
    fields.update(overrides)
    product = Product(**fields)
    session.add(product)
    session.flush()
    return product


def make_draft(session, supplier, items) -> PurchaseOrder:
    """A draft order for the supplier; items is a list of (product, quantity)."""
    po = PurchaseOrder(supplier=supplier, status="draft", created_by="system")
    for product, quantity in items:
        po.lines.append(PoLine(product=product, quantity=quantity, unit_cost=product.unit_cost))
    session.add(po)
    session.flush()
    return po


def make_received(session, supplier, items, received_at: datetime, sent_at: datetime | None = None) -> PurchaseOrder:
    """An order that arrived; sent in time for the supplier's lead time unless sent_at says otherwise."""
    po = make_draft(session, supplier, items)
    po.status = "received"
    po.received_at = received_at
    po.sent_at = po.created_at = sent_at or received_at - timedelta(days=supplier.lead_time_days)
    session.flush()
    return po
