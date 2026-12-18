"""Waste: stock thrown away, with a reason and what it cost at the time."""
from decimal import Decimal

import pytest
from sqlalchemy import select

from restock.models import AuditEntry, Product, StockMovement
from restock.services import stock
from restock.services.checker import run_check
from restock.services.stock import StockError
from tests.helpers import make_product, make_supplier


def _movements(session):
    return session.scalars(select(StockMovement).order_by(StockMovement.id)).all()


def test_waste_takes_stock_out_and_keeps_the_cost(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=10, unit_cost=Decimal("2.80"))
    movement = stock.record_waste(product, 4, "expired", "mouldy")
    db_session.flush()
    product.unit_cost = Decimal("9.99")
    db_session.commit()
    assert product.stock == 6
    assert (movement.change, movement.stock_after, movement.reason, movement.actor) == (-4, 6, "waste", "manager")
    assert (movement.waste_reason, movement.unit_cost, movement.note) == ("expired", Decimal("2.80"), "mouldy")


@pytest.mark.parametrize("quantity, reason", [(0, "expired"), (-1, "expired"), (1, ""), (1, "stolen")])
def test_waste_refuses_bad_input(db_session, quantity, reason):
    product = make_product(db_session, make_supplier(db_session), stock=10)
    with pytest.raises(StockError):
        stock.record_waste(product, quantity, reason)
    assert product.stock == 10
    assert _movements(db_session) == []


def test_waste_cannot_go_below_zero(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=3)
    with pytest.raises(StockError, match="Only 3 of CB-1KG in stock."):
        stock.record_waste(product, 4, "damaged")
    assert product.stock == 3
    assert _movements(db_session) == []


def test_check_orders_a_product_that_waste_made_low(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=6, reorder_point=5)
    db_session.commit()
    assert run_check("manager").products_added == 0
    stock.record_waste(product, 1, "spilled")
    db_session.commit()
    assert run_check("manager").products_added == 1


def _post(client, product, **data):
    data = {"product_id": product.id, "kind": "waste", "quantity": "4", "waste_reason": "expired", "note": "", **data}
    return client.post("/stock/change", data=data)


def _product(session, stock=10):
    product = make_product(session, make_supplier(session), stock=stock)
    session.commit()
    return product


def _refused(session, response, product, message, stock=10):
    session.expire_all()
    assert response.status_code == 200
    assert message in response.get_data(as_text=True)
    assert session.get(Product, product.id).stock == stock
    assert _movements(session) == []


def test_record_waste_from_the_form(logged_in, db_session):
    product = _product(db_session)
    response = _post(logged_in, product)
    assert response.status_code == 302
    db_session.expire_all()
    assert db_session.get(Product, product.id).stock == 6
    (movement,) = _movements(db_session)
    assert (movement.reason, movement.waste_reason, movement.note) == ("waste", "expired", None)
    entry = db_session.scalars(select(AuditEntry).where(AuditEntry.action == "stock.wasted")).one()
    assert (entry.actor, entry.target, entry.details) == ("manager", "CB-1KG", "4 expired, now 6")
    assert "Recorded 4 of CB-1KG as waste." in logged_in.get("/").get_data(as_text=True)


def test_waste_needs_a_reason(logged_in, db_session):
    product = _product(db_session)
    response = _post(logged_in, product, waste_reason="")
    _refused(db_session, response, product, "Choose a reason for the waste.")
    html = response.get_data(as_text=True)
    assert html.index("Choose a reason for the waste.") > html.index('name="waste_reason"')


@pytest.mark.parametrize("kind, note", [("sale", ""), ("adjustment", "recount")])
def test_reason_without_waste_is_refused(logged_in, db_session, kind, note):
    product = _product(db_session)
    response = _post(logged_in, product, kind=kind, note=note)
    _refused(db_session, response, product, "A reason is only for waste. Set Kind to Waste, or clear the reason.")


@pytest.mark.parametrize("quantity", ["0", "-4"])
def test_waste_quantity_must_be_positive(logged_in, db_session, quantity):
    product = _product(db_session)
    _refused(db_session, _post(logged_in, product, quantity=quantity), product, "Waste must be at least 1.")


def test_waste_more_than_stock_is_a_form_error(logged_in, db_session):
    product = _product(db_session, stock=1)
    _refused(db_session, _post(logged_in, product, quantity="5"), product, "Only 1 of CB-1KG in stock.", stock=1)
