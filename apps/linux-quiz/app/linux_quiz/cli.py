"""`flask ltq ...` commands. `prepare` runs in the Kubernetes initContainer before the app starts."""
import logging
from pathlib import Path

import click
from flask import Flask, current_app
from flask_migrate import upgrade
from sqlalchemy import text

from linux_quiz.extensions import db
from linux_quiz.services.content_loader import ContentError, ContentSet, load_all, sync

log = logging.getLogger(__name__)

# Any fixed number: every pod's initContainer takes the same Postgres advisory lock, so only one migrates.
PREPARE_LOCK_ID = 424242


def load_content() -> ContentSet:
    """Load and validate every content file; raises ContentError without touching the database."""
    return load_all(Path(current_app.config["LTQ_CONTENT_DIR"]))


def run_content_sync(content: ContentSet) -> None:
    report = sync(content)
    log.info("content sync: %d created, %d updated, %d deactivated",
             report.created, report.updated, report.deactivated)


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
        try:
            prepare()
        except ContentError as exc:
            raise click.ClickException(f"content is invalid, nothing was changed: {exc}") from exc
        click.echo("prepare: done")
