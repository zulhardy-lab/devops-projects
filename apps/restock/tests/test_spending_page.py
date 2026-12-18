"""The Spending page and the spend tile on Stock."""
import re
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from restock.blueprints.spending import routes
from restock.services import stock
from tests.helpers import make_draft, make_product, make_received, make_supplier

TODAY = date(2026, 12, 19)
NOON = datetime(2026, 12, 19, 4, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr("restock.blueprints.spending.routes.local_today", lambda: TODAY)
    monkeypatch.setattr("restock.blueprints.stock.routes.local_today", lambda: TODAY)


def _page(client, path="/spending"):
    response = client.get(path)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _shop(session):
    supplier = make_supplier(session)
    product = make_product(session, supplier, name="Beans", stock=10)
    make_received(session, supplier, [(product, 10)], NOON)
    make_draft(session, supplier, [(product, 4)]).status = "sent"
    movement = stock.record_waste(product, 2, "expired")
    movement.created_at = NOON
    session.commit()


def test_spending_needs_login(client):
    response = client.get("/spending")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login?next=%2Fspending"


def test_tiles_and_sections(logged_in, db_session):
    _shop(db_session)
    html = _page(logged_in)
    for tile in ('"today">S$125.00<', '"week">S$125.00<', '"month">S$125.00<', '"arriving">S$50.00<',
                 '"wasted">S$25.00<', '"stock-value">S$100.00<'):
        assert f"data-tile={tile}" in html
    for text in ("1 order received", "1 order sent", "20.0% of spend", "no spend by this day last week",
                 "no spend by this day last month",
                 "at today&#39;s unit cost", "This month, 1 Dec to 19 Dec", "1 of 1", "Expired", "Most wasted"):
        assert text in html, text
    for heading in ("Where the money went", "Spend over time", "By supplier", "Top products", "Waste"):
        assert re.search(rf"<h[23][^>]*>{heading}</h[23]>", html), heading


@pytest.mark.parametrize("change, text", [
    (8, "+8% vs last week"), (-3, "\u22123% vs last week"), (0, "about the same as last week"), (None, "no spend by this day last week"),
])
def test_change_wording(logged_in, db_session, monkeypatch, change, text):
    real = routes.summary
    monkeypatch.setattr(routes, "summary", lambda today: replace(real(today), week_change=change))
    assert text in _page(logged_in)


def test_monday_does_not_deny_last_weeks_spend(logged_in, db_session, monkeypatch):
    """On a Monday only last Monday is compared; the rest of last week was spent all the same."""
    monkeypatch.setattr(routes, "local_today", lambda: date(2026, 12, 21))
    _shop(db_session)  # received on Saturday 19 December
    html = _page(logged_in, "/spending?period=quarter")
    assert "Week of 14 Dec: S$125.00" in html
    assert "no spend by this day last week" in html
    assert "no spend last week" not in html


@pytest.mark.parametrize("key, label, bars", [("week", "This week", 7), ("month", "This month", 31), ("quarter", "3 months", 13)])
def test_each_period(logged_in, db_session, key, label, bars):
    _shop(db_session)
    html = _page(logged_in, f"/spending?period={key}")
    assert html.count('class="spend-col"') == bars
    assert len(re.findall(r"<tr data-bar>", html)) == bars  # the same numbers as a table, for screen readers
    assert re.findall(r'<a class="filter"[^>]*aria-current="true"[^>]*>([^<]+)</a>', html) == [label]


@pytest.mark.parametrize("value", ["", "WEEK", "<script>alert(1)</script>"])
def test_unknown_period_shows_month(logged_in, db_session, value):
    response = logged_in.get("/spending", query_string={"period": value})
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert re.findall(r'<a class="filter"[^>]*aria-current="true"[^>]*>([^<]+)</a>', html) == ["This month"]
    assert "alert(1)" not in html


@pytest.mark.parametrize("key", ["week", "month", "quarter"])
def test_empty_shop(logged_in, db_session, key):
    html = _page(logged_in, f"/spending?period={key}")
    assert "Nothing was received in this period." in html
    assert "No waste recorded in this period." in html


def test_first_day_of_a_period_is_one_date(logged_in, db_session, monkeypatch):
    monkeypatch.setattr(routes, "local_today", lambda: date(2026, 12, 1))
    assert re.search(r"This month, 1 Dec\s*<", _page(logged_in))


def test_names_are_escaped(logged_in, db_session):
    supplier = make_supplier(db_session, name="A & <i>B</i>")
    product = make_product(db_session, supplier, name='<b>Beans & "Co"</b>')
    make_received(db_session, supplier, [(product, 10)], NOON)
    db_session.commit()
    html = _page(logged_in)
    assert "<b>Beans" not in html and "<i>B" not in html
    assert "&lt;b&gt;Beans &amp;" in html


def test_stock_page_links_to_spending(logged_in, db_session):
    html = _page(logged_in, "/")
    assert 'data-tile="spent-month">S$0.00<' in html
    _shop(db_session)
    tile = re.search(r'<a class="tile[^"]*" href="/spending">.*?</a>', _page(logged_in, "/"), re.S).group(0)
    assert 'data-tile="spent-month">S$125.00<' in tile and "Spent this month" in tile


def test_amounts_have_thousands_separators(logged_in, db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, unit_cost=Decimal("2.00"))
    make_received(db_session, supplier, [(product, 1500)], NOON)
    db_session.commit()
    html = _page(logged_in)
    assert "S$3,000.00" in html and ">1,500<" in html and ">4,000<" in html
