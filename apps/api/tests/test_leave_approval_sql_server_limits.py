"""
v2.31.3: Azure SQL compatibility of every Team Member Leave Approval path at
production scale.

SQLite (local/CI) does not enforce two limits Azure SQL does, and both have
already broken the live sync step (v2.31.2 column length, v2.31.3 parameter
count). This runs the whole leave approval sync stage (reconcile, baseline,
queue, provenance observation, in-app inbox), the email delivery job and the
approval/notification endpoints over a data set larger than Production
(140 clients, 400 Front of House employees, 3,200 decided + 80 pending
requests, 70 clients with a customer approver, 70 without) and fails on:

* any statement binding 2,100 or more parameters (SQL Server's hard limit);
* any flushed string longer than its column's declared length;
* any executed statement that does not compile for the mssql dialect.

Synthetic data only; no network (null mail transport, FakeBamboo).
"""
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import String, event
from sqlalchemy.dialects import mssql
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ClauseElement

from app.main import app
from app.models import Client, Employee, EmployeeClientAssignment, LeaveRequest, LeaveType, UserClientAssignment
from app.models.assignment import CLIENT_USER
from app.models.leave_approval import LeaveApprovalNotification
from app.services.notifications import leave_approval_notifications as notif
from app.services.sync import stages
from tests import test_leave_approval as base

SQL_SERVER_MAX_PARAMS = 2100
CLIENTS, EMPLOYEES, DECIDED, PENDING = 140, 400, 3200, 80


@pytest.fixture()
def env(monkeypatch):
    yield from base.env.__wrapped__(monkeypatch)


class Guard:
    def __init__(self, session: Session) -> None:
        self.engine = session.get_bind()
        self.session = session
        self.max_params = 0
        self.statements = 0
        self.violations: list[str] = []

    def _cursor(self, conn, cursor, statement, parameters, context, executemany):
        if executemany:
            return
        n = len(parameters or ())
        self.max_params = max(self.max_params, n)
        self.statements += 1
        if n >= SQL_SERVER_MAX_PARAMS:
            self.violations.append(f"{n} parameters: {statement[:160]}")

    def _execute(self, conn, clauseelement, multiparams, params, execution_options):
        if isinstance(clauseelement, ClauseElement):
            try:
                clauseelement.compile(dialect=mssql.dialect())
            except Exception as exc:  # noqa: BLE001 - recorded as a violation
                self.violations.append(f"mssql compile {type(exc).__name__}: {exc}"[:240])

    def _flush(self, session, flush_context, instances):
        for obj in list(session.new) + list(session.dirty):
            table = getattr(obj, "__table__", None)
            if table is None:
                continue
            for col in table.columns:
                length = getattr(col.type, "length", None)
                if not isinstance(col.type, String) or not length:
                    continue
                value = getattr(obj, col.key, None)
                if isinstance(value, str) and len(value) > length:
                    self.violations.append(f"{table.name}.{col.name}: {len(value)} > {length}")

    def __enter__(self):
        event.listen(self.engine, "before_cursor_execute", self._cursor)
        event.listen(self.engine, "before_execute", self._execute)
        event.listen(self.session, "before_flush", self._flush)
        return self

    def __exit__(self, *exc):
        event.remove(self.engine, "before_cursor_execute", self._cursor)
        event.remove(self.engine, "before_execute", self._execute)
        event.remove(self.session, "before_flush", self._flush)


def _scale(env):
    db = env.db
    lt = db.query(LeaveType).one()
    clients = [Client(name=f"Scale Client {i}", name_normalized=f"scaleclient{i}", source_key=f"scale{i}")
               for i in range(CLIENTS)]
    db.add_all(clients)
    db.flush()
    approvers = []
    for i in range(len(clients)):
        u = base._user(f"scale_cu_{i}")
        db.add(u)
        approvers.append(u)
    db.flush()
    # Odd-numbered clients have no approver, so the "no approver" (unroutable)
    # path runs at scale too.
    db.add_all(UserClientAssignment(user_id=u.id, client_id=c.id, assignment_type=CLIENT_USER)
               for i, (u, c) in enumerate(zip(approvers, clients, strict=True)) if i % 2 == 0)
    emps = []
    for i in range(EMPLOYEES):
        e = Employee(bamboo_employee_id=str(20000 + i), first_name=f"Scale{i}", last_name="Test",
                     display_name=f"Scale{i} Test", department="Operations")
        db.add(e)
        emps.append(e)
    db.flush()
    db.add_all(EmployeeClientAssignment(employee_id=e.id, client_id=clients[i % CLIENTS].id,
                                        source_key=f"scale-k{i}", status="CURRENT", start_date=date(2024, 1, 1))
               for i, e in enumerate(emps))
    recent = datetime.now(UTC) - timedelta(days=10)
    rows = []
    for i in range(DECIDED + PENDING):
        pending = i >= DECIDED
        rows.append(LeaveRequest(
            employee_id=emps[i % EMPLOYEES].id, leave_type_id=lt.id, bamboo_request_id=str(100000 + i),
            status="requested" if pending else ("approved" if i % 3 else "denied"),
            start_date=date(2027, 3, 1), end_date=date(2027, 3, 2), amount=1, units="days",
            bamboo_created_at=recent, bamboo_updated_at=recent,
            bamboo_last_changed_by=None if pending else "42",
            approve_action=True, bypass_action=True, request_version="f" * 64,
        ))
    db.add_all(rows)
    db.commit()
    pending_ids = [r.bamboo_request_id for r in rows if r.status == "requested"]
    env.settings.bamboo_leave_writeback_test_request_ids += "," + ",".join(pending_ids)
    return approvers, rows


def test_leave_approval_paths_are_azure_sql_compatible_at_production_scale(env, monkeypatch):
    approvers, rows = _scale(env)
    monkeypatch.setattr("app.core.config.get_settings", lambda: env.settings)
    actor = env.users["super"].id
    with Guard(env.db) as guard:
        # 1st run: baseline (no email); 2nd: new versions queue real emails.
        first = stages.leave_approval_stage(env.db, actor_user_id=actor)
        env.db.commit()
        for r in rows[DECIDED:DECIDED + 40]:
            r.request_version = "e" * 64
        env.db.commit()
        second = stages.leave_approval_stage(env.db, actor_user_id=actor)
        env.db.commit()
        delivery = notif.process_leave_approval_notifications(env.db, env.settings)
        env.db.commit()
        for who in ("super", "cu_a"):
            c = env.as_user(who)
            for path in ("/api/v1/leave/approvals", "/api/v1/leave/approvals?status=approved",
                         "/api/v1/leave/approvals?status=rejected", "/api/v1/leave/approvals/count",
                         "/api/v1/leave/notifications"):
                assert c.get(path).status_code == 200, (who, path)
        # A real portal decision (FakeBamboo) with the longest allowed note.
        r = env.requests["foh1"]
        decided = env.as_user("cu_a").post(
            f"/api/v1/leave/approvals/{r.id}/decision",
            json={"decision": "approve", "request_version": r.request_version, "note": "n" * 500},
        )
        assert decided.status_code == 200, decided.text
        stages.leave_approval_stage(env.db, actor_user_id=actor)
        env.db.commit()
        env.as_user("cu_a")
        env.state.actor = approvers[0]
        assert TestClient(app).get("/api/v1/leave/approvals").status_code == 200
    assert guard.violations == [], guard.violations
    assert guard.max_params < SQL_SERVER_MAX_PARAMS
    # The stage itself must be clean - its errors are swallowed into the result.
    for result in (first, second):
        assert result["status"] == "ok", result
        assert "error" not in str(result.get("observed", "")), result
        assert "error" not in str(result.get("inbox", "")), result
    assert first["notifications"]["status"] == "baseline_established"
    assert second["notifications"]["queued"] >= 20
    assert first["notifications"]["unroutable"] >= 40
    assert first["observed"]["observed"] >= DECIDED
    assert delivery.failed == 0
    assert env.db.query(LeaveApprovalNotification).filter_by(status="sent").count() >= 20
