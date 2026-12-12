"""`flask restock ...` commands. `prepare` runs in the Kubernetes initContainer before the app starts."""
import click
from flask import Flask, current_app
from flask_migrate import upgrade
from sqlalchemy import text

from restock.extensions import db
from restock.services.locks import PREPARE_LOCK_ID
from restock.services.seed import seed_demo_data


def prepare() -> None:
    """Migrates the database and adds the demo shop if it is empty. Every pod's initContainer takes the same
    PostgreSQL advisory lock, so only one runs at a time. The lock is session-level, on its own connection."""
    is_postgres = db.engine.dialect.name == "postgresql"
    with db.engine.connect() as lock_conn:
        if is_postgres:
            lock_conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": PREPARE_LOCK_ID})
        try:
            upgrade(directory=current_app.extensions["migrate"].directory)
            seed_demo_data()
            db.session.commit()
        finally:
            if is_postgres:
                lock_conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": PREPARE_LOCK_ID})


def register(app: Flask) -> None:
    @app.cli.group("restock")
    def restock():
        """Restock commands."""

    @restock.command("prepare")
    def prepare_command():
        """Migrate the database and add the demo shop (safe to run from several pods at once)."""
        prepare()
        click.echo("prepare: done")
