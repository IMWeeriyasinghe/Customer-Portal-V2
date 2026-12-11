"""
BambooHR time-off request row parsing shared by the sync (source.py) and the
live Team Member Leave Approval decision path (app/services/leave_approval.py)
- v2.28.0, CP-03. One parser means the sync and the decision path always
compute the same ``request_version`` for the same BambooHR state.

Field names follow the documented GET /api/v1/time_off/requests response
(https://documentation.bamboohr.com/reference/list-time-off-requests.md):
id, employeeId, start, end, created, updated, status{status, lastChanged,
lastChangedByUserId}, type{id, name}, amount{unit, amount},
actions{view, edit, cancel, approve, deny, bypass}, dates, notes.
"""
import hashlib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from app.integrations.bamboo.normalize import bamboo_get_value, clean_text, to_number_or_zero

STATUS_REQUESTED = "requested"
STATUS_APPROVED = "approved"
STATUS_DENIED = "denied"
FINAL_STATUS_FOR_DECISION = {"approve": (STATUS_APPROVED,), "reject": (STATUS_DENIED, "declined")}


def _nested(row: dict, outer: str, inner: str) -> Any:
    value = row.get(outer) if isinstance(row, dict) else None
    if isinstance(value, dict):
        return value.get(inner)
    return None


def parse_date(value: Any) -> date | None:
    text = clean_text(value)
    if not text or text.startswith("0000-00-00"):
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_datetime(value: Any) -> datetime | None:
    """ISO 8601 (BambooHR `updated` is UTC, e.g. 2026-12-01T10:00:00Z). A bare
    date is treated as midnight UTC. Always returns an aware UTC datetime."""
    text = clean_text(value)
    if not text or text.startswith("0000-00-00"):
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        only_date = parse_date(text)
        if only_date is None:
            return None
        parsed = datetime(only_date.year, only_date.month, only_date.day, tzinfo=UTC)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = clean_text(value).lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no"):
        return False
    return None


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; treat them as UTC."""
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def compute_request_version(
    *,
    updated_at: datetime | None,
    start_date: date | None,
    end_date: date | None,
    amount: float,
    units: str,
    type_id: str,
    status: str,
) -> str:
    """Opaque token for "the version of the request a user reviewed"."""
    parts = [
        as_utc(updated_at).isoformat() if updated_at else "",
        start_date.isoformat() if start_date else "",
        end_date.isoformat() if end_date else "",
        f"{float(amount or 0):.4f}",
        (units or "").strip().lower(),
        (type_id or "").strip(),
        (status or "").strip().lower(),
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ParsedTimeOffRequest:
    request_id: str
    employee_bamboo_id: str
    type_id: str
    status: str
    start_date: date | None
    end_date: date | None
    amount: float
    units: str
    created_at: datetime | None
    updated_at: datetime | None
    last_changed_by: str
    approve_action: bool | None
    bypass_action: bool | None
    deny_action: bool | None = None
    # Manager note text (``notes.manager``). Only used as POSITIVE evidence
    # that a portal decision was applied (it carries the ledger's unique
    # portal reference); never part of ``version``.
    manager_note: str = ""

    @property
    def version(self) -> str:
        return compute_request_version(
            updated_at=self.updated_at,
            start_date=self.start_date,
            end_date=self.end_date,
            amount=self.amount,
            units=self.units,
            type_id=self.type_id,
            status=self.status,
        )


def parse_time_off_row(row: dict) -> ParsedTimeOffRequest:
    request_id = clean_text(bamboo_get_value(row, "id", "requestId", "bambooRequestId"))
    emp_id = clean_text(bamboo_get_value(row, "employeeId") or _nested(row, "employee", "id"))
    type_id = clean_text(_nested(row, "type", "id") or bamboo_get_value(row, "leaveTypeId", "timeOffTypeId"))
    amount = _nested(row, "amount", "amount") or bamboo_get_value(row, "amount")
    units = _nested(row, "amount", "unit") or bamboo_get_value(row, "amountUnit", "unit") or "hours"
    status = _nested(row, "status", "status") or bamboo_get_value(row, "status", "requestStatus")
    last_changed_by = _nested(row, "status", "lastChangedByUserId")
    actions = row.get("actions") if isinstance(row, dict) else None
    actions = actions if isinstance(actions, dict) else {}
    return ParsedTimeOffRequest(
        request_id=request_id,
        employee_bamboo_id=emp_id,
        type_id=type_id,
        status=clean_text(status).lower() or "unknown",
        start_date=parse_date(bamboo_get_value(row, "start", "startDate")),
        end_date=parse_date(bamboo_get_value(row, "end", "endDate")),
        amount=to_number_or_zero(amount),
        units=clean_text(units) or "hours",
        created_at=parse_datetime(row.get("created") if isinstance(row, dict) else None),
        updated_at=parse_datetime(row.get("updated") if isinstance(row, dict) else None),
        last_changed_by=clean_text(last_changed_by),
        approve_action=_as_bool(actions.get("approve")) if actions else None,
        bypass_action=_as_bool(actions.get("bypass")) if actions else None,
        deny_action=_as_bool(actions.get("deny")) if actions else None,
        manager_note=_manager_note_text(row),
    )


def _manager_note_text(row: dict) -> str:
    notes = row.get("notes") if isinstance(row, dict) else None
    if isinstance(notes, dict):
        return clean_text(notes.get("manager"))
    if isinstance(notes, list):
        return " ".join(
            clean_text(n.get("note") or n.get("text")) for n in notes
            if isinstance(n, dict) and clean_text(n.get("from") or n.get("type")).lower() == "manager"
        )
    return ""
