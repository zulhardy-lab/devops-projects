from flask import render_template
from sqlalchemy import select

from restock.blueprints.audit import bp
from restock.extensions import db
from restock.models import AuditEntry

LIMIT = 200


@bp.get("")
def index():
    entries = db.session.scalars(
        select(AuditEntry).order_by(AuditEntry.at.desc(), AuditEntry.id.desc()).limit(LIMIT)
    ).all()
    return render_template("audit/index.html", entries=entries, limit=LIMIT)
