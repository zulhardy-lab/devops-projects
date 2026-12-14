import os

from flask_migrate import upgrade
from sqlalchemy import inspect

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
