"""
Audit logging.

Every query is logged as an append-only JSONL record: who asked, what
matters/documents were touched, what was returned. This is the artifact
a firm's compliance/risk team will ask for first -- "show me every
query that touched the Acme matter in the last quarter" needs to be
answerable from this log without reconstructing it from scratch.

JSONL (not a database) is intentional for Phase 1: it's simple, append-
only by nature (hard to silently tamper with via normal file APIs), and
trivially portable. For production multi-user scale, swap the `write`
function to insert into a proper audit table (e.g. Postgres with
row-level immutability / a write-only DB role) without changing callers.
"""
import json
from pathlib import Path

from app.core.config import get_settings
from app.core.models import AuditEvent


def log_event(event: AuditEvent) -> None:
    settings = get_settings()
    if not settings.enable_audit_log:
        return

    path = Path(settings.audit_log_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as f:
        f.write(event.model_dump_json() + "\n")


def read_events(matter_id: str | None = None, user_id: str | None = None) -> list[AuditEvent]:
    """Simple filtered read for the audit trail -- used by an admin
    endpoint, not by end users."""
    settings = get_settings()
    path = Path(settings.audit_log_path)
    if not path.exists():
        return []

    events = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            event = AuditEvent.model_validate_json(line)
            if matter_id and matter_id not in event.matter_ids_accessed:
                continue
            if user_id and event.user_id != user_id:
                continue
            events.append(event)
    return events
