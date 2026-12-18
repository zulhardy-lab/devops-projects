import random

from sqlalchemy import func, select

from restock.extensions import db
from restock.models import AuditEntry, PoLine, Product, PurchaseOrder, StockMovement, Supplier
from restock.models._types import OPEN_STATUSES
from restock.services import seed
from restock.services.checker import run_check
from restock.services.stock import simulate_day


def _count(model):
    return db.session.scalar(select(func.count()).select_from(model))


def test_seed_creates_the_shop_once(db_session):
    assert seed.SHOP_NAME == "Tanjong Caf\u00e9"
    assert seed.seed_demo_data() is True
    db_session.commit()
    assert _count(Supplier) == 4
    assert 28 <= _count(Product) <= 32
    assert all(s.email.endswith(".example") for s in db_session.scalars(select(Supplier)))
    assert all(p.stock > p.reorder_point for p in db_session.scalars(select(Product)))
    assert seed.seed_demo_data() is False
    assert _count(Supplier) == 4


def test_seed_is_tuned_for_the_demo(db_session):
    seed.seed_demo_data()
    products = list(db_session.scalars(select(Product)))
    gaps = [(p.stock - p.reorder_point, p.daily_sales) for p in products]
    assert sum(g < 0.5 * d for g, d in gaps) == 3
    assert sum(0.5 * d <= g < 1.5 * d for g, d in gaps) == 1
    assert all(g >= 1.5 * d + 1 for g, d in gaps if g >= 0.5 * d and not g < 1.5 * d)


def test_one_simulated_day_makes_two_to_four_low(db_session):
    for number in range(20):
        seed._clear_shop()
        assert seed.seed_demo_data() is True
        simulate_day(rng=random.Random(number))
        low = db_session.scalars(select(Product).where(Product.stock <= Product.reorder_point)).all()
        assert 2 <= len(low) <= 4, f"rng seed {number}: {len(low)} low"
    db_session.rollback()


def test_reset_restores_the_shop_and_keeps_audit(db_session):
    seed.seed_demo_data()
    db_session.commit()
    history = [_count(model) for model in (PurchaseOrder, PoLine, StockMovement)]
    simulate_day(rng=random.Random(1))
    run_check("manager")
    db_session.commit()
    open_orders = select(PurchaseOrder).where(PurchaseOrder.status.in_(OPEN_STATUSES))
    assert db_session.scalars(open_orders).all() and _count(StockMovement) > history[2]
    earlier = _count(AuditEntry)
    assert earlier >= 2

    assert seed.reset_demo_data() is True

    assert db_session.scalars(open_orders).all() == []
    assert [_count(model) for model in (PurchaseOrder, PoLine, StockMovement)] == history  # the sample history is back
    assert _count(Supplier) == 4 and 28 <= _count(Product) <= 32
    assert all(p.stock > p.reorder_point for p in db_session.scalars(select(Product)))
    actions = [a.action for a in db_session.scalars(select(AuditEntry).order_by(AuditEntry.id))]
    assert len(actions) == earlier + 1
    assert actions[-1] == "demo.reset"


def test_reset_gives_up_when_the_check_lock_is_busy(db_session, monkeypatch):
    seed.seed_demo_data()
    db_session.commit()
    monkeypatch.setattr(seed, "wait_lock", lambda lock_id: False)
    assert seed.reset_demo_data() is False
    assert _count(AuditEntry) == 0


def test_reset_locks_orders_then_products_before_deleting(db_session):
    from sqlalchemy import event

    seed.seed_demo_data()
    db_session.commit()
    seen = []

    def spy(state):
        statement = state.statement
        table = getattr(getattr(statement, "table", None), "name", None)
        if state.is_delete:
            seen.append(("delete", table))
        elif state.is_select and statement._for_update_arg is not None:
            seen.append(("lock", statement.column_descriptions[0]["entity"].__tablename__))

    event.listen(db_session, "do_orm_execute", spy)
    try:
        assert seed.reset_demo_data() is True
    finally:
        event.remove(db_session, "do_orm_execute", spy)
    assert seen[:3] == [("lock", "purchase_orders"), ("lock", "products"), ("delete", "po_lines")]


def test_reset_leaves_no_stale_objects_in_the_session(db_session):
    """SQLite reuses ids, so an object kept from before the reset could stand in for a new row."""
    seed.seed_demo_data()
    db_session.commit()
    simulate_day(rng=random.Random(1))
    db_session.commit()
    loaded = list(db_session.scalars(select(Product))) + list(db_session.scalars(select(AuditEntry)))
    assert seed.reset_demo_data() is True
    assert [obj for obj in loaded if obj in db_session] == []
