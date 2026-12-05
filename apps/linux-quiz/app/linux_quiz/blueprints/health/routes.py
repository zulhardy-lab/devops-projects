import logging

from flask import jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from linux_quiz.blueprints.health import bp
from linux_quiz.extensions import db, limiter

log = logging.getLogger(__name__)


@bp.get("/healthz")
@limiter.exempt
def healthz():
    """The process is up. Used by the liveness probe."""
    return jsonify(status="ok")


@bp.get("/readyz")
@limiter.exempt
def readyz():
    """The database answers. Used by the readiness probe."""
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        db.session.rollback()
        log.warning("readiness check failed: %s", exc.__class__.__name__)
        return jsonify(status="database unavailable"), 503
    return jsonify(status="ok")
