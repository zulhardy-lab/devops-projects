from sqlalchemy import func, inspect, select

from restock import create_app
from restock.cli import prepare
from restock.extensions import db
from restock.models import Product


def test_prepare_migrates_and_seeds(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "prepared.db").as_posix())
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    application = create_app("testing")
    with application.app_context():
        prepare()
        assert "products" in inspect(db.engine).get_table_names()
        first = db.session.scalar(select(func.count()).select_from(Product))
        assert 28 <= first <= 32
        prepare()
        assert db.session.scalar(select(func.count()).select_from(Product)) == first
        db.session.remove()
        db.engine.dispose()


def test_prepare_command_is_registered(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "cmd.db").as_posix())
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    application = create_app("testing")
    result = application.test_cli_runner().invoke(args=["restock", "prepare"])
    assert result.exit_code == 0, result.output
    assert "prepare: done" in result.output
    with application.app_context():
        db.session.remove()
        db.engine.dispose()


def test_container_without_database_is_seeded():
    application = create_app("testing")
    with application.app_context():
        assert db.session.scalar(select(func.count()).select_from(Product)) >= 28
        db.session.remove()
        db.engine.dispose()
