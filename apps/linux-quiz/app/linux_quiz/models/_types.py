from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def one_of(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


TZ = DateTime(timezone=True)

USER_KINDS = ("guest", "registered", "synthetic")
DIFFICULTIES = ("beginner", "intermediate", "advanced")
SEVERITIES = ("SEV-1", "SEV-2", "SEV-3", "SEV-4")
ANSWER_KINDS = ("exact", "regex")
MODES = ("study", "incident")
ATTEMPT_STATUSES = ("open", "solved", "revealed", "failed", "skipped", "timed_out", "abandoned")
