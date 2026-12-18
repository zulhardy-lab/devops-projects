"""Restock: automatic stock replenishment. Flask app factory."""
import logging
import os

from flask import Flask, Request
from flask.sessions import SecureCookieSessionInterface
from sqlalchemy.pool import StaticPool
from werkzeug.middleware.proxy_fix import ProxyFix

from restock.config import get_config
from restock.extensions import csrf, db, limiter, migrate

log = logging.getLogger(__name__)
MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations")

# (label, endpoint, icon name from templates/_icons.html)
NAV = [
    ("Stock", "stock.index", "stock"),
    ("Orders", "orders.index", "orders"),
    ("Spending", "spending.index", "spending"),
    ("Suppliers", "suppliers.index", "suppliers"),
    ("Audit log", "audit.index", "audit"),
    ("Demo tools", "demo.index", "demo"),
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

    from restock import cli, filters, models, security  # noqa: F401  (models register their tables on db.metadata)
    from restock.blueprints.health import bp as health_bp
    from restock.blueprints.help import bp as help_bp

    from restock.blueprints.auth import bp as auth_bp
    from restock.services.stock import MAX_CSV_BYTES
    from restock.blueprints.audit import bp as audit_bp
    from restock.blueprints.demo import bp as demo_bp
    from restock.blueprints.orders import bp as orders_bp
    from restock.blueprints.spending import bp as spending_bp
    from restock.blueprints.stock import bp as stock_bp
    from restock.blueprints.suppliers import bp as suppliers_bp

    app.config["MAX_CONTENT_LENGTH"] = MAX_CSV_BYTES + 100_000  # the CSV plus the multipart envelope and CSRF field
    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(stock_bp)
    app.register_blueprint(suppliers_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(spending_bp)
    app.register_blueprint(audit_bp)
    app.register_blueprint(demo_bp)
    app.register_blueprint(help_bp)
    filters.register(app)
    cli.register(app)
    app.before_request(_require_login)
    security.register(app)
    app.context_processor(lambda: _nav_context(app))

    app.config["SECRET_KEY"] = app.config["SECRET_KEY_FROM_ENV"]
    app.session_interface = _KeyLoadingSessionInterface()

    if app.config["RESTOCK_EPHEMERAL_DB"]:
        with app.app_context():
            db.create_all()
            from restock.services.seed import seed_demo_data

            seed_demo_data()
            db.session.commit()
    return app


_NO_SESSION_PATHS = ("/healthz", "/readyz")


class _KeyLoadingSessionInterface(SecureCookieSessionInterface):
    """Without SECRET_KEY in the environment, every pod uses the key stored in the database. It is loaded
    when a worker opens its first session, not at start-up (`flask restock prepare` imports the app before
    the tables exist) and not in a before_request hook (Flask opens the session before those run). Health
    probes and static files open no session and never touch it."""

    def open_session(self, app: Flask, request: Request):
        if request.path in _NO_SESSION_PATHS or request.path.startswith(app.static_url_path + "/"):
            return None
        if not app.config.get("SECRET_KEY"):
            from restock.services.app_settings import get_or_create_secret_key

            app.config["SECRET_KEY"] = get_or_create_secret_key()
        return super().open_session(app, request)


def _require_login():
    """Default deny: everything but the public endpoints needs the manager login. An unknown path
    (no endpoint) counts as protected, so it also goes to the login page."""
    from urllib.parse import quote

    from flask import redirect, request

    from restock.services.auth import PUBLIC_ENDPOINTS, is_logged_in

    if request.endpoint in PUBLIC_ENDPOINTS or is_logged_in():
        return None
    target = request.full_path.rstrip("?") if request.method in ("GET", "HEAD") else "/"
    return redirect("/login?next=" + quote(target, safe=""))


def _nav_context(app: Flask) -> dict:
    """The sidebar: only the pages that exist, the number of drafts on Orders, and a log-out form while the
    manager is signed in. Signed out, nothing touches the database."""
    from flask import session
    from sqlalchemy import func, select

    from restock.models import PurchaseOrder
    from restock.services.mailer import SHOP_NAME

    logged_in = bool(session.get("manager"))
    waiting = 0
    if logged_in:
        waiting = db.session.scalar(
            select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.status == "draft")
        )
    return {
        "logged_in": logged_in,
        "nav_items": [item for item in NAV if item[1] in app.view_functions],
        "show_logout": logged_in and "auth.logout" in app.view_functions,
        "has_help": "help.index" in app.view_functions,
        "waiting_orders": waiting,
        "shop_name": SHOP_NAME,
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
