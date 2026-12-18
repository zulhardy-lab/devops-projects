"""Every figure on the Spending page."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from restock.models import StockMovement
from restock.services.spending import TOP, axis_top, breakdown, month_spend, summary
from tests.helpers import make_draft, make_product, make_received, make_supplier

TODAY = date(2026, 12, 19)  # a Saturday
KEYS = ["week", "month", "quarter"]


def noon(day, month=12):
    return datetime(2026, month, day, 4, 0, tzinfo=timezone.utc)  # 12:00 in Singapore


def waste(session, product, quantity, at, reason="expired"):
    session.add(StockMovement(product=product, change=-quantity, stock_after=0, reason="waste", actor="manager",
                              waste_reason=reason, unit_cost=product.unit_cost, created_at=at))
    session.flush()


def test_only_received_orders_are_spend(db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier)
    for status in ("draft", "sent", "send_failed", "rejected", "received"):
        po = make_draft(db_session, supplier, [(product, 10)])
        po.status, po.sent_at = status, noon(19)
        po.received_at = noon(19) if status == "received" else None
    db_session.commit()
    figures = summary(TODAY)
    assert (figures.today, figures.today_orders) == (Decimal("125.00"), 1)
    assert (figures.arriving, figures.arriving_orders) == (Decimal("125.00"), 1)
    assert figures.week == figures.month == month_spend(TODAY) == Decimal("125.00")


def test_spend_falls_on_the_singapore_day(db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, unit_cost=Decimal("1.00"))
    make_received(db_session, supplier, [(product, 10)], datetime(2026, 12, 18, 15, 30, tzinfo=timezone.utc))  # 23:30
    make_received(db_session, supplier, [(product, 7)], datetime(2026, 12, 18, 16, 30, tzinfo=timezone.utc))  # 00:30
    db_session.commit()
    assert summary(TODAY).today == Decimal("7.00")
    assert [bar.amount for bar in breakdown("week", TODAY).bars[4:6]] == [Decimal("10.00"), Decimal("7.00")]


def test_past_figures_survive_a_price_change(db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, stock=2)
    make_received(db_session, supplier, [(product, 10)], noon(3))
    waste(db_session, product, 2, noon(4))
    product.unit_cost = Decimal("99.00")
    db_session.commit()
    figures = summary(TODAY)
    assert (figures.month, figures.wasted, figures.stock_value) == (Decimal("125.00"), Decimal("25.00"), Decimal("198.00"))
    assert figures.waste_share == Decimal("20.0")


def test_comparisons(db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, unit_cost=Decimal("1.00"))
    make_received(db_session, supplier, [(product, 150)], noon(14))
    make_received(db_session, supplier, [(product, 100)], noon(12))  # Saturday last week
    make_received(db_session, supplier, [(product, 500)], noon(13))  # Sunday last week: not reached yet this week
    db_session.commit()
    figures = summary(TODAY)
    assert (figures.week, figures.week_change) == (Decimal("150.00"), 50)
    assert figures.month_change is None
    make_received(db_session, supplier, [(product, 1000)], noon(19, month=11))
    make_received(db_session, supplier, [(product, 9000)], noon(20, month=11))  # after the 19th: not compared
    db_session.commit()
    assert summary(TODAY).month_change == -25


def test_percentages_round_half_up(db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, unit_cost=Decimal("1.00"))
    make_received(db_session, supplier, [(product, 1005)], noon(14))
    make_received(db_session, supplier, [(product, 1000)], noon(7))
    db_session.commit()
    assert summary(TODAY).week_change == 1  # 0.5%


@pytest.mark.parametrize("key", KEYS)
def test_breakdown_adds_up(db_session, key):
    kopi = make_supplier(db_session, name="Kopi Co")
    milk = make_supplier(db_session, name="Milk Co")
    beans = make_product(db_session, kopi, sku="BEANS", unit_cost=Decimal("12.35"))
    tea = make_product(db_session, kopi, sku="TEA", unit_cost=Decimal("0.10"))
    fresh = make_product(db_session, milk, sku="FRESH", unit_cost=Decimal("5.60"))
    make_received(db_session, kopi, [(beans, 10), (tea, 3)], noon(15))
    make_received(db_session, milk, [(fresh, 50)], noon(16))
    make_received(db_session, milk, [(fresh, 7)], noon(2))
    make_received(db_session, milk, [(fresh, 7)], noon(21, month=9))  # the first day of the 3 months
    make_received(db_session, milk, [(fresh, 999)], noon(20, month=9))  # the day before: too old
    waste(db_session, fresh, 4, noon(17))
    waste(db_session, fresh, 1, noon(18), reason="spilled")
    waste(db_session, beans, 1, noon(18), reason="spilled")
    db_session.commit()
    result = breakdown(key, TODAY)
    assert result.total == {"week": Decimal("403.80"), "month": Decimal("443.00"), "quarter": Decimal("482.20")}[key]
    assert sum(bar.amount for bar in result.bars) == result.total == sum(row.spend for row in result.suppliers)
    assert [row.name for row in result.suppliers] == ["Milk Co", "Kopi Co"]
    assert [row.name for row in result.products] == ["Product FRESH", "Product BEANS", "Product TEA"]
    assert sum(row.amount for row in result.products) == result.total
    assert result.wasted == sum(row.amount for row in result.reasons) == Decimal("40.35")
    assert [(row.label, row.amount) for row in result.reasons] == [
        ("Expired", Decimal("22.40")), ("Spilled or made wrong", Decimal("17.95"))]
    assert [row.width for row in result.reasons] == [100, 80]
    assert [(row.name, row.quantity) for row in result.wasted_products] == [("Product FRESH", 5), ("Product BEANS", 1)]
    peaks = [bar for bar in result.bars if bar.peak]
    assert len(peaks) == 1 and peaks[0].amount == max(bar.amount for bar in result.bars)
    assert all(0 < bar.height <= 180 for bar in result.bars if bar.amount)


def test_supplier_share_and_orders(db_session):
    big, small = make_supplier(db_session, name="Big"), make_supplier(db_session, name="Small")
    product = make_product(db_session, big, unit_cost=Decimal("1.00"))
    make_received(db_session, big, [(product, 60)], noon(14))
    make_received(db_session, big, [(product, 15)], noon(15))
    make_received(db_session, small, [(product, 25)], noon(15))
    db_session.commit()
    rows = breakdown("week", TODAY).suppliers
    assert [(row.name, row.share, row.orders) for row in rows] == [("Big", 75, 2), ("Small", 25, 1)]


def test_lists_stop_at_five(db_session):
    supplier = make_supplier(db_session)
    for number in range(1, 8):
        product = make_product(db_session, supplier, sku=f"P{number}", unit_cost=Decimal("1.00"))
        make_received(db_session, supplier, [(product, number)], noon(14))
        waste(db_session, product, number, noon(15))
    db_session.commit()
    result = breakdown("week", TODAY)
    for rows in (result.products, result.wasted_products):
        assert [row.quantity for row in rows] == [7, 6, 5, 4, 3]
        assert len(rows) == TOP


@pytest.mark.parametrize("lead, days, on_time", [(3, 3, 1), (3, 4, 0), (0, 0, 1), (0, 1, 0)])
def test_on_time(db_session, lead, days, on_time):
    supplier = make_supplier(db_session, lead_time_days=lead)
    product = make_product(db_session, supplier)
    sent = datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)  # 08:00; received at 23:00 counts as the same day
    make_received(db_session, supplier, [(product, 1)], sent + timedelta(days=days, hours=15), sent)
    db_session.commit()
    assert breakdown("week", TODAY).suppliers[0].on_time == on_time


def test_supplier_spend_follows_the_order(db_session):
    old, new = make_supplier(db_session, name="Old"), make_supplier(db_session, name="New")
    product = make_product(db_session, old)
    make_received(db_session, old, [(product, 1)], noon(14))
    product.supplier = new
    db_session.commit()
    assert [row.name for row in breakdown("week", TODAY).suppliers] == ["Old"]


def test_stock_value_counts_inactive_products(db_session):
    supplier = make_supplier(db_session)
    make_product(db_session, supplier, sku="A", stock=2, unit_cost=Decimal("1.50"))
    make_product(db_session, supplier, sku="B", stock=3, unit_cost=Decimal("2.00"), active=False)
    db_session.commit()
    assert summary(TODAY).stock_value == Decimal("9.00")


def test_empty_shop(db_session):
    figures = summary(TODAY)
    assert (figures.today, figures.week, figures.month, figures.arriving, figures.wasted, figures.stock_value) == (0,) * 6
    assert (figures.week_change, figures.month_change, figures.waste_share) == (None, None, None)
    for key in KEYS:
        result = breakdown(key, TODAY)
        assert (result.total, result.wasted, result.waste_share, result.ticks) == (0, 0, None, [20, 10, 0])
        assert not (result.suppliers or result.products or result.reasons or result.wasted_products)
        assert not any(bar.peak or bar.height for bar in result.bars)


def test_free_goods_do_not_divide_by_zero(db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, unit_cost=Decimal("0.00"))
    make_received(db_session, supplier, [(product, 5)], noon(14))
    waste(db_session, product, 1, noon(15))
    db_session.commit()
    result = breakdown("week", TODAY)
    assert (result.suppliers[0].share, result.suppliers[0].orders) == (0, 1)
    assert (result.reasons[0].width, result.waste_share) == (0, None)
    assert not any(bar.height for bar in result.bars)
    assert summary(TODAY).waste_share is None


@pytest.mark.parametrize("highest, top", [
    ("0", 20), ("20", 20), ("20.01", 40), ("21", 40), ("4766", 6000), ("8931", 10000), ("1234567", 2000000),
])
def test_axis_top(highest, top):
    assert axis_top(Decimal(highest)) == top


def test_a_tiny_bar_is_still_visible(db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, unit_cost=Decimal("1.00"))
    make_received(db_session, supplier, [(product, 1)], noon(14))
    make_received(db_session, supplier, [(product, 9000)], noon(15))
    db_session.commit()
    bars = breakdown("week", TODAY).bars
    assert bars[0].height == 2
    assert bars[1].height == 162
    assert breakdown("week", TODAY).ticks == [10000, 5000, 0]
