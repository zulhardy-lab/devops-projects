"""Linux Troubleshooting Academy: Flask app factory."""
import logging
import os

from flask import Flask, Request
from flask.sessions import SecureCookieSessionInterface
from sqlalchemy.pool import StaticPool
from werkzeug.middleware.proxy_fix import ProxyFix

from linux_quiz.config import get_config
from linux_quiz.extensions import csrf, db, limiter, migrate

log = logging.getLogger(__name__)
MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations")


def create_app(config_name: str | None = None) -> Flask:
    config_class = get_config(config_name or os.environ.get("LTQ_CONFIG") or "production")
    app = Flask(__name__)
    app.config.from_object(config_class)
    app.config.update(config_class.from_env())
    logging.basicConfig(level=app.config["LOG_LEVEL"], format="%(asctime)s %(levelname)s %(name)s %(message)s")

    _configure_database(app)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db, directory=MIGRATIONS_DIR, render_as_batch=True)
    csrf.init_app(app)
    limiter.init_app(app)

    from linux_quiz import cli, models, security  # noqa: F401  (models register their tables on db.metadata)
    from linux_quiz.blueprints.bank import bp as bank_bp
    from linux_quiz.blueprints.dashboard import bp as dashboard_bp
    from linux_quiz.blueprints.health import bp as health_bp
    from linux_quiz.blueprints.play import bp as play_bp
    from linux_quiz.blueprints.progress import bp as progress_bp
    from linux_quiz.services import identity
    from linux_quiz.services.shell import shell_info

    app.register_blueprint(health_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(play_bp)
    app.register_blueprint(bank_bp)
    app.register_blueprint(progress_bp)
    cli.register(app)
    security.register(app)
    identity.register(app)
    app.context_processor(lambda: {"shell": shell_info()})

    app.config["SECRET_KEY"] = app.config["SECRET_KEY_FROM_ENV"]
    app.session_interface = _KeyLoadingSessionInterface()

    if app.config["LTQ_EPHEMERAL_DB"]:
        with app.app_context():
            db.create_all()
            cli.run_content_sync(cli.load_content())
    return app


_NO_SESSION_PATHS = ("/healthz", "/readyz")


class _KeyLoadingSessionInterface(SecureCookieSessionInterface):
    """Without SECRET_KEY in the environment, every pod uses the key stored in the database. It is loaded
    when a worker opens its first session, not at start-up (`flask ltq prepare` imports the app before the
    tables exist) and not in a before_request hook (Flask opens the session before those run, so a worker's
    first page or POST would fail). Health probes and static files open no session and never touch it."""

    def open_session(self, app: Flask, request: Request):
        if request.path in _NO_SESSION_PATHS or request.path.startswith(app.static_url_path + "/"):
            return None
        if not app.config.get("SECRET_KEY"):
            from linux_quiz.services.app_settings import get_or_create_secret_key

            app.config["SECRET_KEY"] = get_or_create_secret_key()
        return super().open_session(app, request)


def _configure_database(app: Flask) -> None:
    url = app.config["DATABASE_URL"]
    if url:
        app.config["SQLALCHEMY_DATABASE_URI"] = url
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
        app.config["LTQ_EPHEMERAL_DB"] = False
        return
    if app.config["REQUIRE_DATABASE"]:
        raise RuntimeError("REQUIRE_DATABASE is true but DATABASE_URL is not set; refusing to start")
    # No database configured: one shared in-memory SQLite connection. Used by the CI integration test,
    # which runs the image alone. Everything is lost when the process stops.
    log.warning("DATABASE_URL is not set: using an in-memory database; all progress is lost on restart")
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "poolclass": StaticPool,
        "connect_args": {"check_same_thread": False},
    }
    app.config["LTQ_EPHEMERAL_DB"] = True
