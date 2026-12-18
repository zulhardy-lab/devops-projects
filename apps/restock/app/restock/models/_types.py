from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def one_of(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


TZ = DateTime(timezone=True)

PO_STATUSES = ("draft", "sent", "send_failed", "rejected", "received")
OPEN_STATUSES = ("draft", "sent", "send_failed")
MOVEMENT_REASONS = ("sale", "simulated_sale", "adjustment", "import", "received", "waste")
# Why stock was thrown away: what the ledger stores, and what the manager reads.
WASTE_REASONS = {"expired": "Expired", "damaged": "Damaged", "spilled": "Spilled or made wrong", "other": "Other"}
ACTORS = ("manager", "system")
