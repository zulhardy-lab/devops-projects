from restock.extensions import db
from restock.models import AuditEntry


def record(actor: str, action: str, target: str = "", details: str = "") -> AuditEntry:
    """Add an audit entry to the session. The caller commits, so the entry lands with the change it describes."""
    entry = AuditEntry(actor=actor, action=action, target=target, details=details)
    db.session.add(entry)
    return entry
