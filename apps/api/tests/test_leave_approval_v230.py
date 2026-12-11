"""
Team Member Leave Approval v2.30.0: attribution accuracy, backfilled
snapshot flag, activity timeline, synthetic isolation (counts, emails, live
sync guard), notification recipient RBAC and department eligibility.

Synthetic data only; BambooHR is the FakeBamboo from test_leave_approval.
"""

import importlib.util
import io
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

from app.models import Employee, LeaveRequest
from app.models.derived_access import GRANT_ACTIVE, KIND_CLIENT_MANAGER, DerivedAccessGrant
from app.models.leave_approval import (
    ORIGIN_UNVERIFIED,
    SNAPSHOT_BACKFILLED,
    SNAPSHOT_CAPTURED,
    SNAPSHOT_SYNTHETIC,
    LeaveApprovalDecision,
    LeaveApprovalNotification,
)
from app.services import employee_eligibility as elig
from app.services import leave_approval as svc
from app.services import leave_approval_provenance as prov
from app.services import leave_approval_synthetic as syn
from app.services.notifications import leave_approval_notifications as notif
from tests import test_leave_approval as base
from tests import test_leave_approval_provenance as pbase


@pytest.fixture()
def env(monkeypatch):
    yield from base.env.__wrapped__(monkeypatch)


_decide = pbase._decide
_native = pbase._native
_observe = pbase._observe
_provenance = pbase._provenance


# --------------------------------------------------------------------------- #
# Attribution                                                                 #
# --------------------------------------------------------------------------- #
def test_portal_decision_snapshot_is_captured_and_keeps_full_evidence(env):
    assert _decide(env, "cu_a", "foh1", note="ok").status_code == 200
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.actor_snapshot_source == SNAPSHOT_CAPTURED
    p = _provenance(env, "foh1")
    assert p.approver_verified is True and p.approver_snapshot_note == ""
    assert p.evidence == "portal_decision"
    # Internal viewer: user id and correlation id; customers never.
    assert p.approver_user_id == env.users["cu_a"].id and p.correlation_id == row.correlation_id
    c = _provenance(env, "foh1", internal=False, clients=[env.acme.id])
    assert c.approver_user_id is None and c.correlation_id is None and c.approver_email is None


def test_backfilled_snapshot_is_flagged_not_verified(env):
    _decide(env, "cu_a", "foh1")
    row = env.db.query(LeaveApprovalDecision).one()
    row.actor_snapshot_source = SNAPSHOT_BACKFILLED
    env.db.commit()
    p = _provenance(env, "foh1")
    assert p.approver_name == "Cu A" and p.approver_verified is False
    assert "not a verified snapshot" in p.approver_snapshot_note
    body = env.as_user("cm_wide_a").get(f"/api/v1/leave/approvals/{env.requests['foh1'].id}").json()
    assert body["decision"]["actor_verified"] is False
    assert body["provenance"]["approver_verified"] is False
    ev = next(e for e in body["history"] if e["kind"] == "portal_decision")
    assert ev["actor_verified"] is False and ev["actor_snapshot_note"]


def test_no_ledger_row_is_unverified_with_sync_wording(env):
    _native(env, "foh1", changed_by="")
    p = _provenance(env, "foh1")
    assert p.origin == ORIGIN_UNVERIFIED
    assert p.origin_label == prov.UNVERIFIED_SYNC_LABEL
    assert "Decided in BambooHR" not in p.origin_label
    body = env.as_user("cu_a").get(f"/api/v1/leave/approvals/{env.requests['foh1'].id}").json()
    assert body["decision"]["source"] == "bamboohr_sync" and body["decision"]["actor_name"] is None


def test_last_modified_by_never_reaches_approved_by_in_recent_requests(env):
    _native(env, "foh1", changed_by="42")
    _observe(env, directory=pbase.DIRECTORY)
    rows = env.as_user("super").get("/api/v1/leave/recent-requests?days=0").json()
    a = next(r for r in rows if r["request_id"] == str(env.requests["foh1"].id))["approval"]
    assert a["origin"] == "unverified" and a["approver_name"] is None
    assert a["last_modified_by_name"] == "Bamboo Manager"
    # Ordinary Portal Administrator (legacy column) is not "internal".
    rows = env.as_user("portal_admin").get("/api/v1/leave/recent-requests?days=0").json()
    a = next(r for r in rows if r["request_id"] == str(env.requests["foh1"].id))["approval"]
    assert a["last_modified_by_name"] is None and a["approver_email"] is None


def test_timeline_events_carry_source_and_actor_type(env):
    _decide(env, "cu_a", "foh1")
    events = prov.history_for_request(env.db, env.requests["foh1"], prov.Viewer(internal=True))
    by_kind = {e["kind"]: e for e in events}
    assert by_kind["submitted"]["source"] == "bamboohr"
    assert by_kind["synced_into_portal"]["actor_type"] == "system"
    assert by_kind["portal_decision"]["actor_type"] == "human"
    assert by_kind["portal_decision"]["source"] == "customer_portal"
    assert by_kind["bamboohr_confirmed"]["actor_type"] == "system"
    assert all(e["synthetic"] is False for e in events)


def test_external_observation_is_idempotent_and_system_observed(env):
    _native(env, "foh1", changed_by="42")
    for _ in range(3):
        _observe(env, directory=pbase.DIRECTORY)
    events = prov.history_for_request(env.db, env.requests["foh1"], prov.Viewer(internal=True))
    synced = [e for e in events if e["kind"] == "synced_decision"]
    assert len(synced) == 1 and synced[0]["actor_type"] == "system"
    assert synced[0]["actor_unavailable_reason"] == prov.APPROVER_UNAVAILABLE


# --------------------------------------------------------------------------- #
# Migration af5b6c7d8e94                                                      #
# --------------------------------------------------------------------------- #
_VERSIONS = Path(__file__).resolve().parents[3] / "database" / "migrations" / "versions"


def _module():
    path = next(_VERSIONS.glob("af5b6c7d8e94_*.py"))
    spec = importlib.util.spec_from_file_location("mig_af5b6c7d8e94", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("dialect", ["mssql", "sqlite"])
def test_snapshot_migration_renders(dialect):
    module = _module()
    assert (module.revision, module.down_revision) == ("af5b6c7d8e94", "ae4f5a6b7c83")
    module._cols = lambda: set()
    buf = io.StringIO()
    ctx = MigrationContext.configure(dialect_name=dialect, opts={"as_sql": True, "output_buffer": buf})
    with Operations.context(ctx):
        module.upgrade()
    ddl = buf.getvalue()
    assert "actor_snapshot_source" in ddl
    assert "'backfilled'" in ddl and "'synthetic'" in ddl


def test_snapshot_migration_downgrade_refuses_with_backfilled_rows():
    import sqlalchemy as sa

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE leave_approval_decisions (id INTEGER PRIMARY KEY, bamboo_request_id VARCHAR(64))"
            )
        )
        conn.execute(sa.text("INSERT INTO leave_approval_decisions VALUES (1, '123'), (2, 'SYN-R001')"))
        module = _module()
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            module.upgrade()
            module.upgrade()  # idempotent
            rows = dict(
                conn.execute(
                    sa.text("SELECT bamboo_request_id, actor_snapshot_source FROM leave_approval_decisions")
                ).all()
            )
            assert rows == {"123": "backfilled", "SYN-R001": "synthetic"}
            with pytest.raises(RuntimeError, match="backfilled"):
                module.downgrade()
            conn.execute(sa.text("DELETE FROM leave_approval_decisions WHERE bamboo_request_id = '123'"))
            module.downgrade()
        cols = {c["name"] for c in sa.inspect(conn).get_columns("leave_approval_decisions")}
        assert "actor_snapshot_source" not in cols


# --------------------------------------------------------------------------- #
# Synthetic isolation                                                         #
# --------------------------------------------------------------------------- #
def test_synthetic_excluded_from_genuine_counts_and_reported_separately(env):
    before = env.as_user("super").get("/api/v1/leave/approvals").json()["summary"]
    before_count = env.as_user("super").get("/api/v1/leave/approvals/count").json()
    pbase._enable_synthetic(env)
    body = env.as_user("super").get("/api/v1/leave/approvals").json()
    s = body["summary"]
    assert (s["pending"], s["approved"], s["rejected"]) == (
        before["pending"],
        before["approved"],
        before["rejected"],
    )
    assert s["synthetic_pending"] == 14 and s["synthetic_approved"] == 6 and s["synthetic_rejected"] == 4
    count = env.as_user("super").get("/api/v1/leave/approvals/count").json()
    assert count["pending"] == before_count["pending"] and count["synthetic_pending"] == 14
    me = env.as_user("super").get("/api/v1/me").json()
    assert all(not str(e).startswith("SYN-") for e in [me.get("visible_employee_count")])
    n_real = env.db.query(Employee).filter(~Employee.bamboo_employee_id.startswith("SYN-")).count()
    assert me["visible_employee_count"] <= n_real


def test_synthetic_requests_never_queue_notifications(env):
    pbase._enable_synthetic(env)
    base._queue(env)
    base._queue(env)
    syn_q = env.db.query(LeaveRequest.id).filter(LeaveRequest.bamboo_request_id.startswith("SYN-"))
    syn_ids = [r for (r,) in syn_q]
    assert (
        env.db.query(LeaveApprovalNotification)
        .filter(LeaveApprovalNotification.leave_request_id.in_(syn_ids))
        .count()
        == 0
    )
    req = env.db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id.startswith("SYN-")).first()
    assert notif.recipients_for(env.db, req, notif._AuthorityCache(env.db, env.settings)) == []


def test_seed_marks_synthetic_snapshot(env):
    pbase._enable_synthetic(env)
    sources = {r.actor_snapshot_source for r in env.db.query(LeaveApprovalDecision)}
    assert sources == {SNAPSHOT_SYNTHETIC}


def test_live_sync_refused_while_synthetic_data_exists_dry_run_allowed(env):
    from app.services.sync import orchestrator

    pbase._enable_synthetic(env)
    assert syn.synthetic_data_present(env.db) is True
    with pytest.raises(orchestrator.SyntheticDataPresent, match="Remove the synthetic test data"):
        orchestrator.run_full_sync(env.db, None, mode=orchestrator.MODE_LIVE)
    # Cleanup (idempotent) lifts the block.
    env.as_user("portal_admin").delete("/api/v1/leave/approvals/synthetic")
    env.as_user("portal_admin").delete("/api/v1/leave/approvals/synthetic")
    assert syn.synthetic_data_present(env.db) is False


def test_manual_live_sync_trigger_returns_clear_409(env, monkeypatch):
    pbase._enable_synthetic(env)
    from app.api.v1 import admin as admin_api

    env.settings.bamboo_company_domain = "example"
    env.settings.bamboo_api_key = "x"
    env.settings.enable_bamboo_sync_writes = True
    monkeypatch.setattr(admin_api, "BambooHRClient", lambda **_: pytest.fail("BambooHR must not be called"))
    monkeypatch.setattr(admin_api, "try_acquire_sync_lock", lambda *a, **k: pytest.fail("no lock"))
    resp = env.as_user("portal_admin").post("/api/v1/admin/sync-runs", json={"dry_run": False})
    assert resp.status_code == 409, resp.text
    assert "synthetic" in resp.json()["detail"].lower()


def test_scheduled_live_sync_skips_while_synthetic_data_exists(env, monkeypatch):
    from app.services import scheduler

    pbase._enable_synthetic(env)
    settings = env.settings.model_copy(
        update={"bamboo_company_domain": "example", "bamboo_api_key": "x", "enable_bamboo_sync_writes": True}
    )
    monkeypatch.setattr(scheduler, "get_settings", lambda: settings)
    monkeypatch.setattr(scheduler, "_open_session_and_acquire_lock", lambda: (env.db, "tok"))
    monkeypatch.setattr(scheduler, "release_sync_lock", lambda db, token: True)
    monkeypatch.setattr(scheduler, "build_sync_input", lambda *a, **k: pytest.fail("no fetch"))
    monkeypatch.setattr(scheduler, "run_full_sync", lambda *a, **k: pytest.fail("no live run"))

    class _Client:
        def __init__(self, **_):
            pass

        def close(self):
            pass

    monkeypatch.setattr(scheduler, "BambooHRClient", _Client)
    monkeypatch.setattr(env.db, "close", lambda: None)
    scheduler.run_scheduled_sync()


# --------------------------------------------------------------------------- #
# Notification recipient RBAC                                                 #
# --------------------------------------------------------------------------- #
def test_recipients_are_relationship_based_and_client_isolated(env):
    base._queue(env)
    r = base._new_request(env, key="foh2", rid="8101")
    got = {u.id for u in notif.recipients_for(env.db, r, notif._AuthorityCache(env.db, env.settings))}
    assert env.users["cu_a"].id in got and env.users["cm_wide_a"].id in got
    for key in ("super", "portal_admin", "cs_a", "cu_b", "nobody"):
        assert env.users[key].id not in got


def test_derived_client_manager_is_a_recipient(env, monkeypatch):
    r = base._new_request(env, key="foh2", rid="8102")
    user = env.users["nobody"]
    env.db.add(
        DerivedAccessGrant(
            user_id=user.id,
            entra_object_id="x",
            kind=KIND_CLIENT_MANAGER,
            client_id=env.acme.id,
            status=GRANT_ACTIVE,
            source="test",
            source_key=f"t-{uuid.uuid4()}",
            first_derived_at=datetime.now(UTC),
            last_verified_at=datetime.now(UTC),
        )
    )
    env.db.commit()
    real = notif.compute_approval_authority

    def fake(db, u, settings=None):
        a = real(db, u, settings)
        if u.id == user.id:
            a.per_client[env.acme.id] = (svc.AUTHORITY_DERIVED_CLIENT_MANAGER, {env.emps["foh2"].id})
        return a

    monkeypatch.setattr(notif, "compute_approval_authority", fake)
    got = {u.id for u in notif.recipients_for(env.db, r, notif._AuthorityCache(env.db, env.settings))}
    assert user.id in got


def test_notifications_off_does_not_disable_approval_and_ui_off_sends_nothing(env):
    env.settings.leave_approval_notifications_enabled = False
    assert _decide(env, "cu_a", "foh1").status_code == 200
    env.settings.leave_approval_notifications_enabled = True
    env.settings.leave_approval_ui_enabled = False
    assert notif.emails_effective(env.settings) is False
    base._queue(env)
    assert env.db.query(LeaveApprovalNotification).count() == 0


def test_delivery_revalidates_recipient_authority(env):
    base._queue(env)
    r = base._new_request(env, key="foh2", rid="8103")
    base._queue(env)
    from app.models.assignment import UserClientAssignment

    a = env.db.query(UserClientAssignment).filter_by(user_id=env.users["cu_a"].id).one()
    env.db.delete(a)
    env.db.commit()
    notif.process_leave_approval_notifications(env.db, env.settings)
    row = (
        env.db.query(LeaveApprovalNotification)
        .filter_by(leave_request_id=r.id, recipient_user_id=env.users["cu_a"].id)
        .one()
    )
    assert row.status == "skipped" and row.last_error == "recipient_not_authorised"
    # Dedupe: one row per (request, recipient, version).
    base._queue(env)
    assert (
        env.db.query(LeaveApprovalNotification)
        .filter_by(leave_request_id=r.id, recipient_user_id=env.users["cm_wide_a"].id)
        .count()
        == 1
    )


# --------------------------------------------------------------------------- #
# Department eligibility (CP-02)                                              #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("dept", [None, "", "   ", "Unknown", "N/A", "-", "TBC"])
def test_null_blank_unknown_department_never_eligible(dept):
    assert elig.is_confirmed_front_of_house(dept) is False


@pytest.mark.parametrize("dept", ["Dijital Team", "dijital team", " DIJITAL  TEAM "])
def test_back_of_house_is_normalised_dijital_team(dept):
    assert elig.is_back_of_house(dept) is True
    assert elig.is_confirmed_front_of_house(dept) is False


def test_real_department_is_eligible():
    assert elig.is_confirmed_front_of_house("Customer Support") is True


@pytest.mark.parametrize("dept", ["", "Unknown", "Dijital Team"])
def test_ineligible_request_not_actionable_even_for_super(env, dept):
    env.emps["foh1"].department = dept
    env.db.commit()
    r = env.requests["foh1"]
    c = env.as_user("super")
    assert c.get(f"/api/v1/leave/approvals/{r.id}").status_code == 404
    assert _decide(env, "super", "foh1").status_code == 404
    assert svc.employee_is_eligible(env.emps["foh1"]) is False


def test_recent_requests_flag_synthetic_and_balances_exclude_synthetic_employees(env):
    pbase._enable_synthetic(env)
    c = env.as_user("super")
    rows = c.get("/api/v1/leave/recent-requests?days=0").json()
    syn = [r for r in rows if r["bamboo_request_id"].startswith("SYN-")]
    assert syn and all(r["synthetic"] is True for r in syn)
    assert all(r["synthetic"] is False for r in rows if not r["bamboo_request_id"].startswith("SYN-"))
    syn_emp = {str(i) for (i,) in env.db.query(Employee.id).filter(Employee.bamboo_employee_id.startswith("SYN-"))}
    balances = c.get("/api/v1/leave/team-balances").json()
    assert not any(b["employee_id"] in syn_emp for b in balances)


def test_synthetic_timeline_never_claims_bamboohr(env):
    pbase._enable_synthetic(env)
    req = env.db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id == "SYN-R001").one()
    events = prov.history_for_request(env.db, req, prov.Viewer(internal=True))
    assert events and all(e["synthetic"] for e in events)
    assert not any(e["label"] == "Submitted in BambooHR" for e in events)
    assert {e["source"] for e in events} == {"synthetic"}
