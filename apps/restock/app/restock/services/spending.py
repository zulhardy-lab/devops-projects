"""The figures on the Spending page. Only reads.

Spend is what received orders cost at the order's own prices, on the day they arrived. Waste is what thrown-away
stock had cost, and is never taken off the spend: the goods were already paid for. Sums are made here, not in
SQL, because SQLite would add money up as floats."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select

from restock.extensions import db
from restock.models import PoLine, Product, PurchaseOrder, StockMovement, Supplier
from restock.models._types import WASTE_REASONS
from restock.services.periods import (
    Span, buckets, local_day, month_to_date, period_span, same_days_last_month, same_days_last_week, utc_bounds,
    week_to_date,
)

TOP = 5  # rows in "Top products" and "Most wasted"
PLOT_HEIGHT = 180  # pixels
ZERO = Decimal("0")


@dataclass(frozen=True)
class Summary:
    today: Decimal
    today_orders: int
    week: Decimal
    week_change: int | None  # percent against the same days last week; None when nothing was spent then
    month: Decimal
    month_change: int | None
    arriving: Decimal
    arriving_orders: int
    wasted: Decimal
    waste_share: Decimal | None  # percent of this month's spend; None without spend
    stock_value: Decimal


@dataclass(frozen=True)
class Bar:
    label: str
    name: str
    amount: Decimal
    height: int
    peak: bool


@dataclass(frozen=True)
class SupplierRow:
    name: str
    spend: Decimal
    share: int
    orders: int
    on_time: int


@dataclass(frozen=True)
class ProductRow:
    name: str
    unit: str
    quantity: int
    amount: Decimal


@dataclass(frozen=True)
class ReasonRow:
    label: str
    amount: Decimal
    width: int


@dataclass(frozen=True)
class Breakdown:
    span: Span
    total: Decimal
    bars: list[Bar]
    ticks: list[int]
    suppliers: list[SupplierRow]
    products: list[ProductRow]
    wasted: Decimal
    waste_share: Decimal | None
    reasons: list[ReasonRow]
    wasted_products: list[ProductRow]


def _received(span: Span) -> list:
    """One row per line of the orders that arrived in the span, with the supplier the order went to."""
    start, end = utc_bounds(span)
    return db.session.execute(
        select(
            PurchaseOrder.id.label("order_id"), PurchaseOrder.received_at, PurchaseOrder.sent_at,
            Supplier.id.label("supplier_id"), Supplier.name.label("supplier"), Supplier.lead_time_days,
            Product.id.label("product_id"), Product.name.label("product"), Product.unit,
            PoLine.quantity, PoLine.unit_cost,
        )
        .join(PoLine, PoLine.po_id == PurchaseOrder.id)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .join(Product, Product.id == PoLine.product_id)
        .where(PurchaseOrder.status == "received", PurchaseOrder.received_at >= start, PurchaseOrder.received_at < end)
    ).all()


def _wasted(span: Span) -> list:
    start, end = utc_bounds(span)
    return db.session.execute(
        select(
            StockMovement.waste_reason, (-StockMovement.change).label("quantity"), StockMovement.unit_cost,
            Product.id.label("product_id"), Product.name.label("product"), Product.unit,
        )
        .join(Product, Product.id == StockMovement.product_id)
        .where(StockMovement.reason == "waste", StockMovement.created_at >= start, StockMovement.created_at < end)
    ).all()


def _cost(rows) -> Decimal:
    return sum((row.quantity * row.unit_cost for row in rows), ZERO)


def _percent(part: Decimal, whole: Decimal, places: str = "1") -> Decimal | None:
    """part as a percentage of whole, rounded half up; None when there is nothing to compare with."""
    if not whole:
        return None
    return (part * 100 / whole).quantize(Decimal(places), ROUND_HALF_UP)


def _change(now: Decimal, before: Decimal) -> int | None:
    change = _percent(now - before, before)
    return None if change is None else int(change)


def month_spend(today: date) -> Decimal:
    return _cost(_received(month_to_date(today)))


def summary(today: date) -> Summary:
    month_span, week_span, last_week = month_to_date(today), week_to_date(today), same_days_last_week(today)
    last_month = same_days_last_month(today)
    # One read covers every span: the 1st of last month is always before last week's Monday.
    rows = [(local_day(row.received_at), row) for row in _received(Span(last_month.first, today))]

    def spent(span: Span) -> Decimal:
        return _cost(row for day, row in rows if day in span)

    sent = db.session.execute(
        select(PurchaseOrder.id, PoLine.quantity, PoLine.unit_cost)
        .join(PoLine, PoLine.po_id == PurchaseOrder.id)
        .where(PurchaseOrder.status == "sent")
    ).all()
    stock = db.session.execute(select(Product.stock.label("quantity"), Product.unit_cost)).all()
    month, week, wasted = spent(month_span), spent(week_span), _cost(_wasted(month_span))
    return Summary(
        today=spent(Span(today, today)),
        today_orders=len({row.order_id for day, row in rows if day == today}),
        week=week,
        week_change=_change(week, spent(last_week)),
        month=month,
        month_change=_change(month, spent(last_month)),
        arriving=_cost(sent),
        arriving_orders=len({row.id for row in sent}),
        wasted=wasted,
        waste_share=_percent(wasted, month, "0.1"),
        stock_value=_cost(stock),
    )


def axis_top(highest: Decimal) -> int:
    """A round number for the top of the chart: 2, 4, 6, 8 or 10 times a power of ten, at least 20."""
    power = 10
    while True:
        for step in (2, 4, 6, 8, 10):
            if step * power >= highest:
                return step * power
        power *= 10


def _bars(key: str, today: date, rows: list) -> tuple[list[Bar], list[int]]:
    spans = buckets(key, today)
    amounts = [ZERO] * len(spans)
    first, days = spans[0].span.first, 7 if key == "quarter" else 1
    for row in rows:
        amounts[(local_day(row.received_at) - first).days // days] += row.quantity * row.unit_cost
    highest = max(amounts)
    top = axis_top(highest)
    peak = amounts.index(highest) if highest else None
    bars = [
        Bar(
            label=bucket.label, name=bucket.name, amount=amount, peak=number == peak,
            height=max(2, round(amount * PLOT_HEIGHT / top)) if amount else 0,
        )
        for number, (bucket, amount) in enumerate(zip(spans, amounts))
    ]
    return bars, [top, top // 2, 0]


def _suppliers(rows: list, total: Decimal) -> list[SupplierRow]:
    by_supplier = defaultdict(list)
    for row in rows:
        by_supplier[row.supplier_id].append(row)
    made = []
    for group in by_supplier.values():
        spend = _cost(group)
        orders = {row.order_id: row for row in group}.values()
        made.append(SupplierRow(
            name=group[0].supplier, spend=spend, share=int(_percent(spend, total) or 0), orders=len(orders),
            on_time=sum(
                local_day(row.received_at) <= local_day(row.sent_at) + timedelta(days=row.lead_time_days)
                for row in orders
            ),
        ))
    return sorted(made, key=lambda row: (-row.spend, row.name.casefold()))


def _products(rows: list) -> list[ProductRow]:
    """The TOP products by cost."""
    by_product = defaultdict(list)
    for row in rows:
        by_product[row.product_id].append(row)
    made = [
        ProductRow(name=group[0].product, unit=group[0].unit, quantity=sum(row.quantity for row in group),
                   amount=_cost(group))
        for group in by_product.values()
    ]
    return sorted(made, key=lambda row: (-row.amount, row.name.casefold()))[:TOP]


def _reasons(rows: list) -> list[ReasonRow]:
    by_reason = defaultdict(list)
    for row in rows:
        by_reason[row.waste_reason].append(row)
    amounts = {WASTE_REASONS[reason]: _cost(group) for reason, group in by_reason.items()}
    highest = max(amounts.values(), default=ZERO)
    made = [ReasonRow(label=label, amount=amount, width=int(_percent(amount, highest) or 0))
            for label, amount in amounts.items()]
    return sorted(made, key=lambda row: (-row.amount, row.label))


def breakdown(key: str, today: date) -> Breakdown:
    span = period_span(key, today)
    received, wasted = _received(span), _wasted(span)
    total, waste_total = _cost(received), _cost(wasted)
    bars, ticks = _bars(key, today, received)
    return Breakdown(
        span=span, total=total, bars=bars, ticks=ticks,
        suppliers=_suppliers(received, total), products=_products(received),
        wasted=waste_total, waste_share=_percent(waste_total, total, "0.1"),
        reasons=_reasons(wasted), wasted_products=_products(wasted),
    )
