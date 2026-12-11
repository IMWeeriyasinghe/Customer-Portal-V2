"""
Synthetic DEV acceptance-test data for Team Member Leave Approval (v2.29.0).

DEV runs with BambooHR write-back OFF and the sync paused, and every DEV
employee has a NULL department (never eligible). To exercise the screens
end to end, a Portal Administrator can seed clearly labelled synthetic data:

* client "[Synthetic] Leave Approval Demo";
* Front of House employees named "[Synthetic] ...", department
  "Synthetic Front of House", BambooHR ids ``SYN-E###``;
* pending / approved / rejected / cancelled requests ``SYN-R###`` (more than
  one page), some with a portal-provenance ledger row, some ``unverified``.

Safety (all enforced in code, tested):

* refused unless LEAVE_APPROVAL_SYNTHETIC_DATA_ENABLED is true AND the
  environment is dev / test / azure-dev - uat and prod are hard-refused
  whatever the flag says;
* a SYN- request is decided ONLY through ``SimulatedBambooClient``, which
  has no network code at all; ``submit_decision`` refuses a SYN- request
  with any other client and refuses a real request with the simulator;
* no email: notifications are queued only by the sync, which never sees
  SYN- rows, and the seed writes no notification rows;
* every synthetic decision is labelled "Synthetic test - BambooHR not
  changed" in the API and UI and is never counted as a BambooHR outcome.

``cleanup_synthetic_data`` removes every synthetic row (audit events are
append-only and stay, already labelled ``synthetic: true``).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import Base
from app.integrations.bamboo.time_off import as_utc, parse_time_off_row
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveRequest, LeaveType
from app.models.leave_approval import (
    ATTRIBUTION_PORTAL,
    ORIGIN_CUSTOMER_PORTAL,
    SNAPSHOT_SYNTHETIC,
    STATE_CONFIRMED,
    SYNTHETIC_PREFIX,
    LeaveApprovalDecision,
)
from app.models.user import User
from app.services.employee_status import ACTIVE_STATUS_CANONICAL

SYNTHETIC_CLIENT_NAME = "[Synthetic] Leave Approval Demo"
SYNTHETIC_CLIENT_KEY = "synthetic-leave-approval-demo"
SYNTHETIC_DEPARTMENT = "Synthetic Front of House"
SYNTHETIC_TYPE_ID = f"{SYNTHETIC_PREFIX}T1"
SYNTHETIC_INTEGRATION_USER = f"{SYNTHETIC_PREFIX}INTEGRATION"
SYNTHETIC_APPROVER_NAME = "[Synthetic] Portal Approver"
SYNTHETIC_APPROVER_EMAIL = "synthetic.approver@example.invalid"
ALLOWED_ENVIRONMENTS = frozenset({"dev", "test", "azure-dev"})

_FIRST = ("Avery", "Blake", "Casey", "Devon", "Emery", "Finley", "Harper", "Jordan")


def synthetic_refusal(settings: Settings) -> str | None:
    """None when synthetic data may be used here."""
    env = (settings.environment or "").strip().lower()
    if env not in ALLOWED_ENVIRONMENTS:
        return "synthetic_refused_in_environment"
    if not settings.leave_approval_synthetic_data_enabled:
        return "synthetic_disabled"
    return None


class SyntheticRefused(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _require(settings: Settings) -> None:
    reason = synthetic_refusal(settings)
    if reason:
        raise SyntheticRefused(reason)


# --------------------------------------------------------------------------- #
# Simulated BambooHR (no network code)                                        #
# --------------------------------------------------------------------------- #
class SimulatedBambooClient:
    """Answers the three calls ``submit_decision`` makes, from the local
    synthetic row. It never imports or constructs an HTTP client."""

    simulated = True

    def __init__(self, db: Session) -> None:
        self._db = db
        self._applied: dict[str, tuple[str, str, datetime]] = {}

    def _request(self, request_id: str) -> LeaveRequest | None:
        rid = str(request_id)
        if not rid.startswith(SYNTHETIC_PREFIX):
            raise SyntheticRefused("synthetic_requires_simulator")
        return self._db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id == rid).one_or_none()

    def get_time_off_request(self, request_id: str) -> dict | None:
        req = self._request(request_id)
        if req is None:
            return None
        status, note, updated = self._applied.get(
            str(request_id), ((req.status or "requested"), "", as_utc(req.bamboo_updated_at) or datetime.now(UTC))
        )
        lt = self._db.get(LeaveType, req.leave_type_id)
        emp = self._db.get(Employee, req.employee_id)
        return {
            "id": req.bamboo_request_id,
            "employeeId": emp.bamboo_employee_id if emp else "",
            "status": {"status": status, "lastChangedByUserId": SYNTHETIC_INTEGRATION_USER},
            "start": req.start_date.isoformat(),
            "end": req.end_date.isoformat(),
            "created": (as_utc(req.bamboo_created_at) or updated).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "updated": updated.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "type": {"id": lt.bamboo_type_id if lt else SYNTHETIC_TYPE_ID, "name": lt.name if lt else ""},
            "amount": {"unit": req.units or "days", "amount": str(req.amount)},
            "actions": {"approve": True, "deny": True, "bypass": True},
            "notes": {"employee": "", "manager": note},
        }

    def _decide(self, request_id: str, status: str, note: str) -> dict:
        req = self._request(request_id)
        if req is None:
            raise SyntheticRefused("not_found")
        # Strictly later than the stored `updated` so the request version moves.
        base = as_utc(req.bamboo_updated_at) or datetime.now(UTC)
        self._applied[str(request_id)] = (status, note, max(datetime.now(UTC), base + timedelta(seconds=1)))
        return {}

    def approve_time_off_request(self, request_id: str, *, note: str, bypass: bool) -> dict:
        return self._decide(request_id, "approved", note)

    def deny_time_off_request(self, request_id: str, *, note: str, bypass: bool) -> dict:
        return self._decide(request_id, "denied", note)

    def close(self) -> None:  # parity with BambooHRClient
        return None


# --------------------------------------------------------------------------- #
# Seed / cleanup                                                              #
# --------------------------------------------------------------------------- #
@dataclass
class SeedResult:
    client_id: uuid.UUID
    employees: int
    requests: int
    created: bool


SYNC_BLOCKED_MESSAGE = (
    "Live BambooHR synchronization is blocked while synthetic leave approval test data exists in this "
    "environment. Remove the synthetic test data first (Leave > Leave Approvals > Remove synthetic test "
    "data), then run the sync again. Dry runs are still allowed."
)


def synthetic_data_present(db: Session) -> bool:
    """True while ANY synthetic leave approval row exists (request, employee,
    leave type or the synthetic client). A live BambooHR sync must not run
    alongside it (v2.30.0) - see app/services/sync/orchestrator.py."""
    if db.query(LeaveRequest.id).filter(LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX)).first():
        return True
    if db.query(Employee.id).filter(Employee.bamboo_employee_id.startswith(SYNTHETIC_PREFIX)).first():
        return True
    if db.query(LeaveType.id).filter(LeaveType.bamboo_type_id == SYNTHETIC_TYPE_ID).first():
        return True
    return synthetic_client(db) is not None


def synthetic_counts(db: Session) -> dict[str, int]:
    """Separate, clearly labelled synthetic counts (never mixed into genuine ones)."""
    base = db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX))
    return {
        "pending": base.filter(LeaveRequest.status == "requested").count(),
        "approved": base.filter(LeaveRequest.status == "approved").count(),
        "rejected": base.filter(LeaveRequest.status.in_(("denied", "declined"))).count(),
    }


def synthetic_client(db: Session) -> Client | None:
    return db.query(Client).filter(Client.source_key == SYNTHETIC_CLIENT_KEY).one_or_none()


def seed_synthetic_data(db: Session, settings: Settings, *, actor: User) -> SeedResult:
    """Idempotent: an existing synthetic client is returned unchanged."""
    _require(settings)
    existing = synthetic_client(db)
    if existing is not None:
        emps = db.query(Employee).filter(Employee.bamboo_employee_id.startswith(SYNTHETIC_PREFIX)).count()
        reqs = db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX)).count()
        return SeedResult(existing.id, emps, reqs, False)

    client = Client(name=SYNTHETIC_CLIENT_NAME, name_normalized="syntheticleaveapprovaldemo",
                    source_key=SYNTHETIC_CLIENT_KEY)
    db.add(client)
    lt = db.query(LeaveType).filter(LeaveType.bamboo_type_id == SYNTHETIC_TYPE_ID).one_or_none()
    if lt is None:
        lt = LeaveType(bamboo_type_id=SYNTHETIC_TYPE_ID, name="[Synthetic] Annual Leave", units="days")
        db.add(lt)
    db.flush()

    employees = []
    for i, first in enumerate(_FIRST, start=1):
        e = Employee(
            bamboo_employee_id=f"{SYNTHETIC_PREFIX}E{i:03d}", employee_number=f"SYN{i:03d}",
            first_name=f"[Synthetic] {first}", last_name="Example", display_name=f"[Synthetic] {first} Example",
            department=SYNTHETIC_DEPARTMENT, status=ACTIVE_STATUS_CANONICAL,
        )
        db.add(e)
        db.flush()
        db.add(EmployeeClientAssignment(employee_id=e.id, client_id=client.id,
                                        source_key=f"{SYNTHETIC_PREFIX}{client.id}-{e.id}", status="CURRENT",
                                        start_date=date(2026, 1, 1)))
        employees.append(e)

    # 14 pending (two pages of 10), 6 approved, 4 rejected, 2 cancelled.
    plan = ["requested"] * 14 + ["approved"] * 6 + ["denied"] * 4 + ["canceled"] * 2
    today = datetime.now(UTC).date()
    now = datetime.now(UTC)
    count = 0
    for n, status in enumerate(plan, start=1):
        emp = employees[n % len(employees)]
        start = today + timedelta(days=7 + n) if status == "requested" else today - timedelta(days=n)
        created = now - timedelta(days=10 + n)
        updated = created if status == "requested" else now - timedelta(days=n % 9, hours=n)
        req = LeaveRequest(
            employee_id=emp.id, client_id=client.id, leave_type_id=lt.id,
            bamboo_request_id=f"{SYNTHETIC_PREFIX}R{n:03d}", status=status,
            start_date=start, end_date=start + timedelta(days=n % 3), amount=float(1 + n % 3), units="days",
            bamboo_created_at=created, bamboo_updated_at=updated,
            bamboo_last_changed_by=SYNTHETIC_INTEGRATION_USER,
            approve_action=True, bypass_action=True, request_version="",
        )
        db.add(req)
        db.flush()
        # The same version the simulator will report, so a decision can match.
        req.request_version = parse_time_off_row(SimulatedBambooClient(db).get_time_off_request(
            req.bamboo_request_id)).version
        count += 1
        # Every other decided request carries portal provenance; the rest stay unverified.
        if status in ("approved", "denied") and n % 2 == 0:
            decided = updated - timedelta(minutes=1)
            db.add(LeaveApprovalDecision(
                leave_request_id=req.id, active_key=None, bamboo_request_id=req.bamboo_request_id,
                employee_id=emp.id, client_id=client.id, actor_user_id=actor.id,
                actor_authority="client_manager", decision="approve" if status == "approved" else "reject",
                note="[Synthetic] Example comment", request_version=req.request_version or "",
                state=STATE_CONFIRMED, confirmed_bamboo_status=status, correlation_id=str(uuid.uuid4()),
                decided_at=decided, completed_at=decided, actor_attribution=ATTRIBUTION_PORTAL,
                origin=ORIGIN_CUSTOMER_PORTAL, actor_name=SYNTHETIC_APPROVER_NAME,
                actor_email=SYNTHETIC_APPROVER_EMAIL, integration_actor=SYNTHETIC_INTEGRATION_USER,
                actor_snapshot_source=SNAPSHOT_SYNTHETIC,
            ))
    db.flush()
    return SeedResult(client.id, len(employees), count, True)


def _fk_columns(target: str):
    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            for fk in col.foreign_keys:
                if fk.column.table.name == target:
                    yield table, col


def cleanup_synthetic_data(db: Session, settings: Settings) -> dict[str, int]:
    """Removes every synthetic row (any table referencing a synthetic request,
    employee, client or a relationship to the synthetic client). Allowed
    whenever the environment is not uat/prod, even with the flag off, so
    leftovers can always be removed."""
    env = (settings.environment or "").strip().lower()
    if env not in ALLOWED_ENVIRONMENTS:
        raise SyntheticRefused("synthetic_refused_in_environment")
    client = synthetic_client(db)
    ids: dict[str, set] = {
        "leave_requests": {r for (r,) in db.query(LeaveRequest.id).filter(
            LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX))},
        "employees": {r for (r,) in db.query(Employee.id).filter(
            Employee.bamboo_employee_id.startswith(SYNTHETIC_PREFIX))},
        "clients": {client.id} if client else set(),
        "leave_types": {r for (r,) in db.query(LeaveType.id).filter(
            LeaveType.bamboo_type_id == SYNTHETIC_TYPE_ID)},
    }
    from app.models.assignment import UserClientAssignment

    ids["user_client_assignments"] = (
        {r for (r,) in db.query(UserClientAssignment.id).filter(UserClientAssignment.client_id == client.id)}
        if client else set()
    )
    removed: dict[str, int] = {}
    # Dependants first (reverse dependency order), then the synthetic rows.
    for table in reversed(Base.metadata.sorted_tables):
        for target, wanted in ids.items():
            if not wanted:
                continue
            if table.name == target:
                res = db.execute(delete(table).where(table.c.id.in_(wanted)))
                removed[table.name] = removed.get(table.name, 0) + (res.rowcount or 0)
                continue
            for t, col in _fk_columns(target):
                if t is table and table.name != "audit_events":
                    res = db.execute(delete(table).where(col.in_(wanted)))
                    if res.rowcount:
                        removed[table.name] = removed.get(table.name, 0) + res.rowcount
    db.flush()
    return removed


__all__ = [
    "SYNC_BLOCKED_MESSAGE",
    "SYNTHETIC_CLIENT_NAME",
    "SimulatedBambooClient",
    "SyntheticRefused",
    "cleanup_synthetic_data",
    "seed_synthetic_data",
    "synthetic_client",
    "synthetic_counts",
    "synthetic_data_present",
    "synthetic_refusal",
]
