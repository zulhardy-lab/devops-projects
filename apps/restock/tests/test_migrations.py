import os

import pytest
from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from restock import create_app
from restock.extensions import db


def test_migrations_match_models(monkeypatch, tmp_path):
    if os.environ.get("TEST_DATABASE_URL"):
        return  # the shared Postgres test database already has the model's tables
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "migrated.db").as_posix())
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    application = create_app("testing")
    with application.app_context():
        upgrade()
        inspector = inspect(db.engine)
        migrated = {t: {c["name"] for c in inspector.get_columns(t)} for t in inspector.get_table_names()}
        migrated.pop("alembic_version")
        models = {t.name: {c.name for c in t.columns} for t in db.metadata.sorted_tables}
        assert migrated == models
        assert any(
            u["name"] == "uq_po_line_product" for u in inspector.get_unique_constraints("po_lines")
        )
        assert {c["name"] for c in inspector.get_check_constraints("products")} >= {
            "ck_products_stock_nonneg", "ck_products_reorder_qty_pos",
        }
        db.engine.dispose()


def _run(sql, **values):
    with db.engine.begin() as connection:
        result = connection.execute(text(sql), values)
        return result.all() if result.returns_rows else None


def _insert_movement(**values):
    values = {"product_id": 1, "change": -1, "stock_after": 5, "actor": "manager",
              "created_at": "2026-12-01 00:00:00+00:00", **values}
    _run(f"INSERT INTO stock_movements ({', '.join(values)}) VALUES ({', '.join(':' + k for k in values)})", **values)


def _empty_database():
    db.session.remove()
    db.drop_all()
    _run("DROP TABLE IF EXISTS alembic_version")


def test_waste_migration_up_and_down(monkeypatch, database_url):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    application = create_app("testing")
    with application.app_context():
        _empty_database()
        try:
            upgrade(revision="0001_initial")
            _run("INSERT INTO suppliers (id, name, email, lead_time_days) VALUES (1, 'S', 's@example.com', 1)")
            _run("INSERT INTO products (id, sku, name, unit, stock, reorder_point, reorder_qty, unit_cost, daily_sales, "
                 "supplier_id, active) VALUES (1, 'A', 'A', 'each', 5, 1, 1, 2.50, 1, 1, :yes)", yes=True)
            _insert_movement(reason="sale")

            upgrade()
            assert _run("SELECT reason, waste_reason, unit_cost FROM stock_movements") == [("sale", None, None)]
            # A pod still on the old version writes movements without the new columns during the rollout.
            _insert_movement(reason="sale")

            for bad in (
                {"reason": "waste", "unit_cost": 2.5},
                {"reason": "waste", "waste_reason": "expired"},
                {"reason": "waste", "waste_reason": "expired", "unit_cost": 2.5, "change": 1},
                {"reason": "waste", "waste_reason": "stolen", "unit_cost": 2.5},
                {"reason": "sale", "waste_reason": "expired"},
                {"reason": "sale", "unit_cost": 2.5},
            ):
                with pytest.raises(IntegrityError):
                    _insert_movement(**bad)

            waste = {"reason": "waste", "unit_cost": 2.5, "change": -2}
            _insert_movement(**waste, waste_reason="expired", note="mouldy")
            _insert_movement(**waste, waste_reason="damaged", note="x" * 200)
            _insert_movement(**waste, waste_reason="other")

            downgrade(revision="0001_initial")
            rows = _run("SELECT change, note FROM stock_movements WHERE reason = 'adjustment' ORDER BY id")
            assert rows[0] == (-2, "Waste (expired): mouldy")
            assert rows[1].note.startswith("Waste (damaged): xxx") and len(rows[1].note) == 200
            assert rows[2] == (-2, "Waste (other)")
            assert len(rows) == 3
            columns = {c["name"] for c in inspect(db.engine).get_columns("stock_movements")}
            assert not columns & {"waste_reason", "unit_cost"}
            with pytest.raises(IntegrityError):
                _insert_movement(reason="waste")
        finally:
            _empty_database()
            db.engine.dispose()
