"""Linux Troubleshooting Academy: Flask app factory."""
import logging
import os

from flask import Flask
from sqlalchemy.pool import StaticPool
from werkzeug.middleware.proxy_fix import ProxyFix

from linux_quiz.config import get_config
from linux_quiz.extensions import csrf, db, limiter, migrate

log = logging.getLogger(__name__)


def create_app(config_name: str | None = None) -> Flask:
    config_class = get_config(config_name or os.environ.get("LTQ_CONFIG") or "production")
    app = Flask(__name__)
    app.config.from_object(config_class)
    app.config.update(config_class.from_env())
    logging.basicConfig(level=app.config["LOG_LEVEL"], format="%(asctime)s %(levelname)s %(name)s %(message)s")

    _configure_database(app)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)

    from linux_quiz.blueprints.health import bp as health_bp

    app.register_blueprint(health_bp)

    with app.app_context():
        if app.config["LTQ_EPHEMERAL_DB"]:
            db.create_all()
        app.config["SECRET_KEY"] = app.config["SECRET_KEY_FROM_ENV"] or "dev-only-replaced-in-task-2"
    return app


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
