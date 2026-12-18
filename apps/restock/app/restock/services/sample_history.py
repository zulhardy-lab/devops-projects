"""Thirteen weeks of received orders and waste for the demo shop, so the Spending page has something to show.

Every supplier delivers once a week, up to yesterday, about a week of sales each time. In the ledger each
delivery comes in, a little of it is thrown away and the rest is sold, so every product ends exactly where it
started: Product.stock is never touched, and the demo's tuning (services/seed.py) stays as it is."""
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select

from restock.extensions import db
from restock.models import PoLine, PurchaseOrder, StockMovement, Supplier
from restock.services.periods import ZONE

SEED = 20261219  # the same history every time
WEEKS = 13
DAYS_BACK = (0, 2, 4, 5)  # per supplier: how long before yesterday the newest delivery came
LATE = {(2, 1), (2, 6), (3, 4), (0, 9)}  # (supplier, week): deliveries that took two days longer
WASTED_A_WEEK = 7
# sku, the most thrown away at once, why
WASTE = [
    ("BRD-WHT-LOAF", 6, "expired"),
    ("BRD-WHM-LOAF", 4, "expired"),
    ("BKY-CRO-12", 2, "expired"),
    ("BKY-TART-24", 2, "damaged"),
    ("MLK-FRESH-2L", 5, "expired"),
    ("CRM-WHIP-1L", 3, "expired"),
    ("EGG-TRAY-30", 2, "damaged"),
    ("MLK-OAT-1L", 3, "spilled"),
    ("BKY-PAN-24", 2, "expired"),
    ("CUP-ICE-16OZ", 2, "damaged"),
    ("KB-ESP-1KG", 2, "spilled"),
    ("SYR-GM-1L", 2, "other"),
]


@dataclass
class Delivery:
    order: PurchaseOrder
    received_on: date
    wasted: dict[str, tuple[int, str, int]]  # sku: quantity, reason, days after the delivery


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    """A Singapore time, as the UTC the database stores."""
    return datetime.combine(day, time(hour, minute), ZONE).astimezone(timezone.utc)


def _delivery(rng: random.Random, supplier: Supplier, received_on: date, late: bool, wasted: dict) -> Delivery:
    sent_at = _at(received_on - timedelta(days=supplier.lead_time_days + (2 if late else 0)), 10)
    order = PurchaseOrder(
        supplier=supplier, status="received", created_by="system", created_at=sent_at - timedelta(minutes=5),
        sent_at=sent_at, received_at=_at(received_on, 9, 30),
    )
    for product in supplier.products:
        quantity = max(1, round(product.daily_sales * 7 * rng.uniform(0.85, 1.15)))
        order.lines.append(PoLine(product=product, quantity=quantity, unit_cost=product.unit_cost))
    return Delivery(order, received_on, wasted)


def _movements(delivery: Delivery, line: PoLine, yesterday: date) -> list[StockMovement]:
    """What happened to one line: it came in, some was thrown away, the rest was sold."""
    product = line.product
    wasted, reason, days = delivery.wasted.get(product.sku, (0, None, 0))
    wasted = min(wasted, line.quantity)
    sold = line.quantity - wasted
    made = [StockMovement(
        product=product, change=line.quantity, stock_after=product.stock + line.quantity, reason="received",
        note=delivery.order.number, actor="system", created_at=delivery.order.received_at,
    )]
    if wasted:
        made.append(StockMovement(
            product=product, change=-wasted, stock_after=product.stock + sold, reason="waste", actor="system",
            waste_reason=reason, unit_cost=line.unit_cost,
            created_at=_at(min(delivery.received_on + timedelta(days=days), yesterday), 18),
        ))
    if sold:
        made.append(StockMovement(
            product=product, change=-sold, stock_after=product.stock, reason="simulated_sale", actor="system",
            created_at=_at(min(delivery.received_on + timedelta(days=6), yesterday), 20),
        ))
    return made


def add_sample_history(today: date) -> None:
    """Adds the history to the freshly seeded shop. Does not commit."""
    rng = random.Random(SEED)
    yesterday = today - timedelta(days=1)
    suppliers = db.session.scalars(select(Supplier).order_by(Supplier.id)).all()
    deliveries = []
    for week in reversed(range(WEEKS)):
        wasted = {
            sku: (rng.randint(1, most), reason, rng.randint(1, 5))
            for sku, most, reason in rng.sample(WASTE, WASTED_A_WEEK)
        }
        for number, supplier in enumerate(suppliers):
            received_on = yesterday - timedelta(days=7 * week + DAYS_BACK[number])
            deliveries.append(_delivery(rng, supplier, received_on, (number, week) in LATE, wasted))
    # Oldest first, so the order numbers follow the dates.
    deliveries.sort(key=lambda delivery: delivery.order.created_at)
    db.session.add_all(delivery.order for delivery in deliveries)
    db.session.flush()  # gives the orders their numbers
    movements = [
        movement for delivery in deliveries for line in delivery.order.lines
        for movement in _movements(delivery, line, yesterday)
    ]
    movements.sort(key=lambda movement: movement.created_at)
    db.session.add_all(movements)
    db.session.flush()
