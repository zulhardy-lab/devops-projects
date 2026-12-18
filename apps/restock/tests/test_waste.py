"""Waste: stock thrown away, with a reason and what it cost at the time."""
from decimal import Decimal

import pytest
from sqlalchemy import select

from restock.models import StockMovement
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
