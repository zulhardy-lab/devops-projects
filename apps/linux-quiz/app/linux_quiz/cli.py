"""`flask ltq ...` commands. `prepare` runs in the Kubernetes initContainer before the app starts."""
import logging

import click
from flask import Flask, current_app
from flask_migrate import upgrade
from sqlalchemy import text

from linux_quiz.extensions import db

log = logging.getLogger(__name__)

# Any fixed number: every pod's initContainer takes the same Postgres advisory lock, so only one migrates.
PREPARE_LOCK_ID = 424242


def load_content():
    """Load and validate the question files. Filled in by the content loader (Task 5)."""
    return None


def run_content_sync(content) -> None:
    """Write the loaded content to the database. Filled in by the content loader (Task 5)."""


def prepare() -> None:
    content = load_content()  # fails before the database is touched if a content file is broken
    is_postgres = db.engine.dialect.name == "postgresql"
    with db.engine.connect() as lock_conn:
        if is_postgres:
            lock_conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": PREPARE_LOCK_ID})
        try:
            upgrade(directory=current_app.extensions["migrate"].directory)
            run_content_sync(content)
        finally:
            if is_postgres:
                lock_conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": PREPARE_LOCK_ID})


def register(app: Flask) -> None:
    @app.cli.group("ltq")
    def ltq():
        """Linux Troubleshooting Academy commands."""

    @ltq.command("prepare")
    def prepare_command():
        """Migrate the database and sync the question content (safe to run from several pods at once)."""
        prepare()
        click.echo("prepare: done")
