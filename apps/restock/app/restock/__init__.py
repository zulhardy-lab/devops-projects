"""Restock: automatic stock replenishment. Flask app factory."""
import logging
import os

from flask import Flask
from sqlalchemy.pool import StaticPool
from werkzeug.middleware.proxy_fix import ProxyFix

from restock.config import get_config
from restock.extensions import csrf, db, limiter, migrate

log = logging.getLogger(__name__)
MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations")

NAV = [
    ("Stock", "stock.index"),
    ("Orders", "orders.index"),
    ("Suppliers", "suppliers.index"),
    ("Audit log", "audit.index"),
    ("Demo", "demo.index"),
]


def create_app(config_name: str | None = None) -> Flask:
    config_class = get_config(config_name or os.environ.get("RESTOCK_CONFIG") or "production")
    app = Flask(__name__)
    app.config.from_object(config_class)
    app.config.update(config_class.from_env())
    logging.basicConfig(level=app.config["LOG_LEVEL"], format="%(asctime)s %(levelname)s %(name)s %(message)s")

    _configure_database(app)
    if app.config["REQUIRE_DATABASE"] and not app.config["MANAGER_PASSWORD"]:
        raise RuntimeError("REQUIRE_DATABASE is true but MANAGER_PASSWORD is not set; refusing to start")
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db, directory=MIGRATIONS_DIR, render_as_batch=True)
    csrf.init_app(app)
    limiter.init_app(app)

    from restock import security
    from restock.blueprints.health import bp as health_bp

    app.register_blueprint(health_bp)
    security.register(app)
    app.context_processor(lambda: _nav_context(app))

    app.config["SECRET_KEY"] = app.config["SECRET_KEY_FROM_ENV"]
    return app


def _nav_context(app: Flask) -> dict:
    """The navbar: only the pages that exist, and a log-out form while the manager is signed in."""
    from flask import session

    items = [(label, endpoint) for label, endpoint in NAV if endpoint in app.view_functions]
    return {
        "logged_in": bool(session.get("manager")),
        "nav_items": items,
        "show_logout": bool(session.get("manager")) and "auth.logout" in app.view_functions,
    }


def _configure_database(app: Flask) -> None:
    url = app.config["DATABASE_URL"]
    if url:
        app.config["SQLALCHEMY_DATABASE_URI"] = url
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
        app.config["RESTOCK_EPHEMERAL_DB"] = False
        return
    if app.config["REQUIRE_DATABASE"]:
        raise RuntimeError("REQUIRE_DATABASE is true but DATABASE_URL is not set; refusing to start")
    # No database configured: one shared in-memory SQLite connection. Used by the CI container test, which
    # runs the image alone. Everything is lost when the process stops.
    log.warning("DATABASE_URL is not set: using an in-memory database; all data is lost on restart")
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "poolclass": StaticPool,
        "connect_args": {"check_same_thread": False},
    }
    app.config["RESTOCK_EPHEMERAL_DB"] = True
