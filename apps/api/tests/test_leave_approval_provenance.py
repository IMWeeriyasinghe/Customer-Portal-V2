"""
Team Member Leave Approval provenance, idempotent sync audit, write-back
banner support and synthetic DEV data (v2.29.0).

Synthetic data only; BambooHR is the FakeBamboo from test_leave_approval
(no network). The synthetic mode is additionally proven never to use it.
"""
import importlib.util
import io
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

from app.models import AuditEvent, Client, Employee, LeaveRequest
from app.models.leave_approval import (
    ORIGIN_BAMBOOHR,
    ORIGIN_CUSTOMER_PORTAL,
    ORIGIN_UNVERIFIED,
    STATE_CONFIRMED,
    LeaveApprovalDecision,
    LeaveExternalDecision,
)
from app.services import leave_approval as svc
from app.services import leave_approval_provenance as prov
from app.services import leave_approval_synthetic as syn
from tests import test_leave_approval as base


@pytest.fixture()
def env(monkeypatch):
    """The v2.28.0 Team Member Leave Approval fixture, reused unchanged."""
    yield from base.env.__wrapped__(monkeypatch)


DIRECTORY = {
    "42": {"id": 42, "employeeId": 0, "firstName": "Bamboo", "lastName": "Manager",
           "email": "bamboo.manager@example.com", "status": "enabled"},
    "1": {"id": 1, "employeeId": 0, "firstName": "Portal", "lastName": "Integration",
          "email": "integration@example.com", "status": "enabled"},
}


def _decide(env, user, key, decision="approve", note=""):
    r = env.requests[key]
    return env.as_user(user).post(
        f"/api/v1/leave/approvals/{r.id}/decision",
        json={"decision": decision, "request_version": r.request_version, "note": note},
    )


def _native(env, key, status="approved", *, changed_by="42", updated=None):
    r = env.requests[key]
    r.status = status
    r.bamboo_last_changed_by = changed_by
    r.bamboo_updated_at = updated or datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    env.db.commit()
    return r


def _observe(env, *, actor=True, directory=None, integration="1"):
    settings = env.settings.model_copy(update={"bamboo_integration_user_id": integration})
    out = prov.observe_external_decisions(
        env.db, settings, actor_user_id=env.users["super"].id if actor else None, directory=directory
    )
    env.db.commit()
    return out


def _provenance(env, key, *, internal=True, clients=()):
    viewer = prov.Viewer(internal=internal, client_ids=frozenset(clients))
    return prov.provenance_for_requests(env.db, [env.requests[key]], viewer).get(env.requests[key].id)


# --------------------------------------------------------------------------- #
# Portal provenance                                                           #
# --------------------------------------------------------------------------- #
def test_portal_decision_is_verified_with_immutable_actor_snapshot(env):
    assert _decide(env, "cu_a", "foh1", note="Enjoy").status_code == 200
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.origin == ORIGIN_CUSTOMER_PORTAL
    assert (row.actor_name, row.actor_email) == ("Cu A", "cu_a@example.com")
    # Human actor and technical integration identity are kept apart.
    assert row.integration_actor == "1"
    assert row.actor_user_id == env.users["cu_a"].id

    # The user later changes: the recorded history does not.
    env.users["cu_a"].display_name = "Renamed Person"
    env.users["cu_a"].email = "renamed@example.com"
    env.db.commit()
    p = _provenance(env, "foh1")
    assert p.origin == ORIGIN_CUSTOMER_PORTAL
    assert (p.approver_name, p.approver_email, p.approver_role) == ("Cu A", "cu_a@example.com", "client_user")
    assert p.approver_note == "Enjoy" and p.confirmation == "confirmed"


def test_reject_is_recorded_with_portal_origin(env):
    assert _decide(env, "cm_wide_a", "foh2", decision="reject").status_code == 200
    p = _provenance(env, "foh2")
    assert p.origin == ORIGIN_CUSTOMER_PORTAL and p.decision == "reject"
    assert p.approver_role == "client_manager"


def test_portal_audit_payload_carries_provenance(env):
    _decide(env, "cu_a", "foh1")
    ev = env.db.query(AuditEvent).filter(AuditEvent.action == "leave_approval.confirmed").one()
    d = ev.details
    assert d["origin"] == "customer_portal"
    assert d["actor_name"] == "Cu A" and d["actor_email"] == "cu_a@example.com"
    assert d["actor_authority"] == "client_user"
    assert d["employee_id"] == str(env.emps["foh1"].id) and d["client_id"] == str(env.acme.id)
    assert d["bamboo_request_id"] == env.requests["foh1"].bamboo_request_id
    assert d["confirmation_status"] == STATE_CONFIRMED and d["outcome"] == "approved"
    assert d["correlation_id"] and d["decided_at"] and d["synthetic"] is False


def test_sync_never_overwrites_a_verified_portal_origin(env):
    _decide(env, "cu_a", "foh1")
    for _ in range(3):
        _observe(env, directory=DIRECTORY)
    assert env.db.query(LeaveExternalDecision).count() == 0
    assert _provenance(env, "foh1").origin == ORIGIN_CUSTOMER_PORTAL


def test_unattributed_portal_attempt_is_unverified(env):
    from app.integrations.bamboo.client import BambooHRWriteOutcomeUnknown

    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    env.fake.apply_on_unknown = True
    _decide(env, "cu_a", "foh1")
    # The sync later sees the final status, last changed by the integration user.
    _native(env, "foh1", changed_by="1", updated=datetime(2026, 12, 2, 10, 0, tzinfo=UTC))
    svc.reconcile_open_decisions(env.db)
    env.db.commit()
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.state == STATE_CONFIRMED and row.actor_attribution == "unconfirmed"
    _observe(env, directory=DIRECTORY)
    p = _provenance(env, "foh1")
    # Last changed by the integration user ("1") - never a BambooHR human.
    assert p.origin == ORIGIN_UNVERIFIED and p.approver_name is None


# --------------------------------------------------------------------------- #
# BambooHR-direct decisions                                                   #
# --------------------------------------------------------------------------- #
def test_different_modifier_is_last_modified_by_never_origin_or_approver(env):
    """v2.30.0: lastChangedByUserId - even resolved to a real, non-integration
    BambooHR user - is "last modified by", never "Approved by", and never
    makes the origin BambooHR."""
    _native(env, "foh1", changed_by="42")
    _observe(env, directory=DIRECTORY)
    p = _provenance(env, "foh1")
    assert p.origin == ORIGIN_UNVERIFIED and p.origin != ORIGIN_BAMBOOHR
    assert p.origin_label == "Observed via BambooHR sync \u2014 approval source unverified"
    assert p.approver_name is None and p.approver_email is None and p.approver_role is None
    assert (p.last_modified_by_name, p.last_modified_by_email) == ("Bamboo Manager", "bamboo.manager@example.com")
    # A customer never sees a BambooHR user's identity.
    c = _provenance(env, "foh1", internal=False, clients=[env.acme.id])
    assert c.origin == ORIGIN_UNVERIFIED and c.last_modified_by_name is None and c.last_modified_by_email is None
    # The evidence itself is kept (append-only), only the classification changed.
    ext = env.db.query(LeaveExternalDecision).one()
    assert ext.integration_actor == "42" and ext.approver_name == "Bamboo Manager"


def test_stored_v229_bamboohr_row_is_displayed_unverified_and_not_rewritten(env):
    _native(env, "foh1", changed_by="42")
    _observe(env, directory=DIRECTORY)
    ext = env.db.query(LeaveExternalDecision).one()
    ext.origin = ORIGIN_BAMBOOHR  # as recorded by v2.29.x
    env.db.commit()
    p = _provenance(env, "foh1")
    assert p.origin == ORIGIN_UNVERIFIED and p.approver_name is None
    env.db.refresh(ext)
    assert ext.origin == ORIGIN_BAMBOOHR


@pytest.mark.parametrize(
    ("directory", "changed_by", "integration"),
    [
        (None, "42", "1"),           # directory not enabled
        (DIRECTORY, "", "1"),        # no last-changed id
        (DIRECTORY, "77", "1"),      # id not resolvable
        (DIRECTORY, "1", "1"),       # the integration itself
        (DIRECTORY, "42", ""),       # integration id not configured
    ],
)
def test_without_evidence_origin_is_unverified(env, directory, changed_by, integration):
    _native(env, "foh1", changed_by=changed_by)
    _observe(env, directory=directory, integration=integration)
    p = _provenance(env, "foh1")
    assert p.origin == ORIGIN_UNVERIFIED
    assert p.approver_name is None and p.confirmation == "confirmed"
    ext = env.db.query(LeaveExternalDecision).one()
    assert ext.integration_actor == changed_by and ext.approver_name == ""


def test_historical_decision_without_observation_is_unverified(env):
    _native(env, "foh2", status="denied")
    p = _provenance(env, "foh2")
    assert p.origin == ORIGIN_UNVERIFIED and p.confirmation == "unavailable"


def test_pending_and_cancelled_have_no_origin(env):
    assert _provenance(env, "foh1") is None
    _native(env, "foh2", status="canceled")
    _observe(env, directory=DIRECTORY)
    assert _provenance(env, "foh2") is None
    assert env.db.query(LeaveExternalDecision).count() == 0


# --------------------------------------------------------------------------- #
# Idempotent audit                                                            #
# --------------------------------------------------------------------------- #
def _ext_events(env):
    return env.db.query(AuditEvent).filter(AuditEvent.action == "leave_approval.external_decision_observed").all()


def test_repeated_syncs_do_not_duplicate_and_redecision_adds_event(env):
    _native(env, "foh1", changed_by="42")
    for _ in range(3):
        _observe(env, directory=DIRECTORY)
    assert env.db.query(LeaveExternalDecision).count() == 1
    first = _ext_events(env)
    assert len(first) == 1
    first_details = dict(first[0].details)
    assert first_details["origin"] == "unverified" and first_details["employee_id"] == str(env.emps["foh1"].id)

    # Re-decided later in BambooHR (new status + new updated): a NEW event.
    _native(env, "foh1", status="denied", changed_by="42", updated=datetime(2026, 12, 5, tzinfo=UTC))
    _observe(env, directory=DIRECTORY)
    _observe(env, directory=DIRECTORY)
    events = _ext_events(env)
    assert len(events) == 2
    env.db.refresh(first[0])
    assert first[0].details == first_details  # never overwritten
    assert _provenance(env, "foh1").decision == "reject"


def test_observation_without_actor_is_audited_later_exactly_once(env):
    _native(env, "foh1")
    _observe(env, actor=False)
    assert env.db.query(LeaveExternalDecision).one().audited_at is None
    assert _ext_events(env) == []
    _observe(env)
    _observe(env)
    assert len(_ext_events(env)) == 1


def test_redecision_after_portal_decision_is_recorded(env):
    _decide(env, "cu_a", "foh1")
    r = env.requests["foh1"]
    env.db.refresh(r)
    later = (r.bamboo_updated_at.replace(tzinfo=UTC) if r.bamboo_updated_at.tzinfo is None
             else r.bamboo_updated_at) + timedelta(days=2)
    _native(env, "foh1", status="denied", changed_by="42", updated=later)
    _observe(env, directory=DIRECTORY)
    p = _provenance(env, "foh1")
    # A later re-decision seen by the sync is unverified - never portal, never BambooHR.
    assert p.origin == ORIGIN_UNVERIFIED and p.decision == "reject"


def test_stage_hook_records_observations(env, monkeypatch):
    from app.services.sync import stages

    monkeypatch.setattr("app.core.config.get_settings", lambda: env.settings)
    _native(env, "foh1")
    out = stages.leave_approval_stage(env.db, actor_user_id=env.users["super"].id)
    assert out["status"] == "ok" and out["observed"]["observed"] == 1


# --------------------------------------------------------------------------- #
# Viewer filtering, cross-client, View-As                                     #
# --------------------------------------------------------------------------- #
def test_customer_sees_portal_name_only_under_own_client(env):
    _decide(env, "cu_a", "foh1")
    own = _provenance(env, "foh1", internal=False, clients=[env.acme.id])
    assert own.approver_name == "Cu A" and own.approver_email is None and own.approver_role is None
    other = _provenance(env, "foh1", internal=False, clients=[env.beta.id])
    assert other.origin == ORIGIN_CUSTOMER_PORTAL and other.approver_name is None and other.approver_note == ""


def test_approvals_api_exposes_filtered_provenance_and_history(env):
    _decide(env, "cu_a", "foh1", note="ok")
    r = env.requests["foh1"]
    body = env.as_user("cm_wide_a").get(f"/api/v1/leave/approvals/{r.id}").json()
    assert body["provenance"]["origin"] == "customer_portal"
    assert body["provenance"]["approver_name"] == "Cu A"
    assert body["provenance"]["approver_email"] is None
    kinds = [e["kind"] for e in body["history"]]
    assert kinds.index("submitted") < kinds.index("portal_decision") < kinds.index("bamboohr_confirmed")
    sup = env.as_user("super").get(f"/api/v1/leave/approvals/{r.id}").json()
    assert sup["provenance"]["approver_email"] == "cu_a@example.com"
    # Cross-client: Beta's user cannot even see the request.
    assert env.as_user("cu_b").get(f"/api/v1/leave/approvals/{r.id}").status_code == 404


def test_view_as_shows_provenance_read_only(env):
    _decide(env, "cu_a", "foh1")
    c = env.as_user("super")
    env.state.effective = env.users["cu_a"]
    env.state.view_as = SimpleNamespace(id="s", target_kind="provisioned")
    body = c.get("/api/v1/leave/approvals?status=all").json()
    row = next(r for r in body["rows"] if r["bamboo_request_id"] == env.requests["foh1"].bamboo_request_id)
    assert row["provenance"]["approver_name"] == "Cu A"
    assert row["provenance"]["approver_email"] is None  # the TARGET's (customer) view
    assert not any(r["can_act"] for r in body["rows"])


def test_recent_requests_carry_approval_and_history_endpoint_scoped(env):
    _decide(env, "cu_a", "foh1")
    _native(env, "foh2", status="denied")
    c = env.as_user("cu_a")
    rows = c.get("/api/v1/leave/recent-requests?days=0").json()
    by_id = {r["bamboo_request_id"]: r for r in rows}
    a = by_id[env.requests["foh1"].bamboo_request_id]["approval"]
    assert a["origin"] == "customer_portal" and a["approver_name"] == "Cu A" and a["approver_email"] is None
    assert by_id[env.requests["foh2"].bamboo_request_id]["approval"]["origin"] == "unverified"
    hist = c.get(f"/api/v1/leave/requests/{env.requests['foh1'].id}/approval-history")
    assert hist.status_code == 200 and any(e["kind"] == "portal_decision" for e in hist.json())
    # Beta's user: not in scope -> 404.
    assert env.as_user("cu_b").get(
        f"/api/v1/leave/requests/{env.requests['foh1'].id}/approval-history").status_code == 404


# --------------------------------------------------------------------------- #
# Write-back disabled + eligibility safety                                    #
# --------------------------------------------------------------------------- #
def test_writeback_disabled_flags_list_and_disables_actions(env):
    env.settings.bamboo_leave_writeback_enabled = False
    body = env.as_user("cu_a").get("/api/v1/leave/approvals").json()
    assert body["writeback_enabled"] is False
    assert body["rows"] and not any(r["can_act"] for r in body["rows"])
    assert _decide(env, "cu_a", "foh1").json()["detail"]["error_code"] == "writeback_disabled"
    assert env.fake.posts == []


@pytest.mark.parametrize("exclusion", [True, False])
def test_back_of_house_and_unknown_department_never_actionable(env, exclusion):
    env.settings.back_of_house_exclusion_enabled = exclusion
    c = env.as_user("super")
    listed = {r["bamboo_request_id"] for r in c.get("/api/v1/leave/approvals?status=all").json()["rows"]}
    for key in ("boh", "unsynced"):
        r = env.requests[key]
        assert r.bamboo_request_id not in listed
        assert _decide(env, "super", key).status_code == 404
    assert env.fake.posts == []


# --------------------------------------------------------------------------- #
# Synthetic DEV data                                                          #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("environment", ["uat", "prod"])
def test_synthetic_mode_hard_refused_in_uat_and_prod(env, environment):
    s = env.settings.model_copy(update={"environment": environment, "leave_approval_synthetic_data_enabled": True})
    assert syn.synthetic_refusal(s) == "synthetic_refused_in_environment"
    with pytest.raises(syn.SyntheticRefused):
        syn.seed_synthetic_data(env.db, s, actor=env.users["portal_admin"])
    with pytest.raises(syn.SyntheticRefused):
        syn.cleanup_synthetic_data(env.db, s)
    env.settings.environment = environment
    env.settings.leave_approval_synthetic_data_enabled = True
    c = env.as_user("portal_admin")
    assert c.post("/api/v1/leave/approvals/synthetic/seed").status_code == 404
    assert c.delete("/api/v1/leave/approvals/synthetic").status_code == 404


def test_synthetic_disabled_by_default(env):
    assert env.settings.leave_approval_synthetic_data_enabled is False
    assert env.as_user("portal_admin").post("/api/v1/leave/approvals/synthetic/seed").status_code == 404


def _enable_synthetic(env):
    env.settings.leave_approval_synthetic_data_enabled = True
    env.settings.bamboo_leave_writeback_enabled = False  # DEV shape
    resp = env.as_user("portal_admin").post("/api/v1/leave/approvals/synthetic/seed")
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_synthetic_seed_admin_only_and_idempotent(env):
    env.settings.leave_approval_synthetic_data_enabled = True
    assert env.as_user("cu_a").post("/api/v1/leave/approvals/synthetic/seed").status_code == 403
    first = _enable_synthetic(env)
    assert first["created"] is True and first["client_name"] == "[Synthetic] Leave Approval Demo"
    again = _enable_synthetic(env)
    assert again["created"] is False and again["requests"] == first["requests"]
    emps = env.db.query(Employee).filter(Employee.bamboo_employee_id.startswith("SYN-")).all()
    assert emps and all(e.first_name.startswith("[Synthetic]") for e in emps)


def test_synthetic_global_view_decide_via_simulator_only(env):
    _enable_synthetic(env)
    c = env.as_user("super")
    body = c.get("/api/v1/leave/approvals").json()
    assert body["synthetic_enabled"] is True and body["writeback_enabled"] is False
    assert "[Synthetic] Leave Approval Demo" in [x["name"] for x in body["clients"]]
    assert body["total"] > body["page_size"]  # pagination exercised
    syn_rows = [r for r in body["rows"] if r["synthetic"]]
    assert syn_rows and all(r["can_act"] for r in syn_rows)
    real_row = c.get(f"/api/v1/leave/approvals/{env.requests['foh1'].id}").json()
    assert real_row["synthetic"] is False and real_row["can_act"] is False

    target = syn_rows[0]
    resp = c.post(f"/api/v1/leave/approvals/{target['id']}/decision",
                  json={"decision": "approve", "request_version": target["request_version"]})
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert "Synthetic test - BambooHR not changed" in out["message"]
    assert out["request"]["provenance"]["synthetic"] is True
    assert out["request"]["provenance"]["synthetic_label"] == "Synthetic test - BambooHR not changed"
    assert env.fake.posts == [] and env.fake.gets == []  # the real client was never touched
    # A real request stays blocked while write-back is off.
    real = env.requests["foh1"]
    resp = c.post(f"/api/v1/leave/approvals/{real.id}/decision",
                  json={"decision": "approve", "request_version": real.request_version})
    assert resp.json()["detail"]["error_code"] == "writeback_disabled"

    # Seeded history mixes portal provenance and unverified.
    hist = c.get("/api/v1/leave/approvals?status=approved").json()["rows"]
    origins = {r["provenance"]["origin"] for r in hist if r["synthetic"]}
    assert origins == {"customer_portal", "unverified"}


def test_synthetic_request_never_reaches_a_real_client(env):
    _enable_synthetic(env)
    req = env.db.query(LeaveRequest).filter(LeaveRequest.status == "requested",
                                            LeaveRequest.bamboo_request_id.startswith("SYN-")).first()
    with pytest.raises(svc.DecisionError) as exc:
        svc.submit_decision(
            env.db, client=env.fake, settings=env.settings, request=req, actor=env.users["super"],
            client_id=None, client_name="", authority_kind="super_administrator", decision="approve",
            note="", request_version=req.request_version,
        )
    assert exc.value.code == "synthetic_requires_simulator"
    assert env.fake.posts == [] and env.fake.gets == []
    # And the simulator refuses real requests.
    with pytest.raises(svc.DecisionError):
        svc.submit_decision(
            env.db, client=syn.SimulatedBambooClient(env.db), settings=env.settings, request=env.requests["foh1"],
            actor=env.users["super"], client_id=None, client_name="", authority_kind="super_administrator",
            decision="approve", note="", request_version=env.requests["foh1"].request_version,
        )
    with pytest.raises(syn.SyntheticRefused):
        syn.SimulatedBambooClient(env.db).get_time_off_request("123")


def test_simulator_has_no_network_code():
    import ast

    tree = ast.parse(Path(syn.__file__).read_text())
    imported = {getattr(n, "module", None) or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    banned = ("httpx", "requests", "app.integrations.bamboo.client", "app.services.notifications",
              "app.services.mail")
    assert not any(m.startswith(banned) for m in imported)


def test_sync_ignores_synthetic_requests(env):
    _enable_synthetic(env)
    _observe(env, directory=DIRECTORY)
    assert env.db.query(LeaveExternalDecision).filter(
        LeaveExternalDecision.bamboo_request_id.startswith("SYN-")).count() == 0


def test_synthetic_cleanup_removes_everything(env):
    _enable_synthetic(env)
    c = env.as_user("super")
    target = next(r for r in c.get("/api/v1/leave/approvals").json()["rows"] if r["synthetic"])
    c.post(f"/api/v1/leave/approvals/{target['id']}/decision",
           json={"decision": "reject", "request_version": target["request_version"]})
    # Flag off: leftovers can still be removed (never in uat/prod).
    env.settings.leave_approval_synthetic_data_enabled = False
    resp = env.as_user("portal_admin").delete("/api/v1/leave/approvals/synthetic")
    assert resp.status_code == 200, resp.text
    assert env.db.query(Client).filter(Client.source_key == syn.SYNTHETIC_CLIENT_KEY).count() == 0
    assert env.db.query(Employee).filter(Employee.bamboo_employee_id.startswith("SYN-")).count() == 0
    assert env.db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id.startswith("SYN-")).count() == 0
    assert env.db.query(LeaveApprovalDecision).filter(
        LeaveApprovalDecision.bamboo_request_id.startswith("SYN-")).count() == 0
    # Real data untouched.
    assert env.db.query(LeaveRequest).count() == len(env.requests)


def test_synthetic_seed_refused_during_view_as(env):
    env.settings.leave_approval_synthetic_data_enabled = True
    c = env.as_user("portal_admin")
    env.state.view_as = SimpleNamespace(id="s", target_kind="provisioned")
    assert c.post("/api/v1/leave/approvals/synthetic/seed").status_code == 403


# --------------------------------------------------------------------------- #
# Migration ae4f5a6b7c83 (offline render)                                     #
# --------------------------------------------------------------------------- #
_VERSIONS = Path(__file__).resolve().parents[3] / "database" / "migrations" / "versions"


def _render(dialect: str) -> str:
    path = next(_VERSIONS.glob("ae4f5a6b7c83_*.py"))
    spec = importlib.util.spec_from_file_location("mig_ae4f5a6b7c83", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module._cols = lambda table: set()
    module._has = lambda table: False
    assert (module.revision, module.down_revision) == ("ae4f5a6b7c83", "ad3e4f5a6b72")
    buf = io.StringIO()
    ctx = MigrationContext.configure(dialect_name=dialect, opts={"as_sql": True, "output_buffer": buf})
    with Operations.context(ctx):
        module.upgrade()
    return buf.getvalue()


@pytest.mark.parametrize("dialect", ["mssql", "sqlite"])
def test_provenance_migration_renders(dialect):
    ddl = _render(dialect)
    assert "CREATE TABLE leave_external_decisions" in ddl
    assert "CONSTRAINT uq_leave_external_decisions_dedupe_key UNIQUE (dedupe_key)" in ddl
    assert "origin" in ddl and "actor_email" in ddl and "integration_actor" in ddl
    if dialect == "mssql":
        assert "ALTER TABLE leave_approval_decisions ADD origin VARCHAR(16)" in ddl


# v2.31.3: Azure SQL rejects a statement with more than 2,100 parameters; the
# observation step ran an unbounded IN over every decided request.
def test_observation_stays_under_the_sql_server_parameter_limit(env):
    from sqlalchemy import event

    from app.models import LeaveType

    lt = env.db.query(LeaveType).first()
    day = datetime(2026, 1, 1, tzinfo=UTC).date()
    emp = env.requests[next(iter(env.requests))].employee_id
    env.db.add_all(
        LeaveRequest(
            employee_id=emp, leave_type_id=lt.id, bamboo_request_id=str(50000 + i), status="approved",
            start_date=day, end_date=day, amount=1,
            units="days", bamboo_last_changed_by="42", bamboo_updated_at=datetime(2026, 1, 2, tzinfo=UTC),
        )
        for i in range(2300)
    )
    env.db.commit()
    biggest = []

    def track(conn, cursor, statement, parameters, context, executemany):
        if not executemany:
            biggest.append(len(parameters or ()))

    engine = env.db.get_bind()
    event.listen(engine, "before_cursor_execute", track)
    try:
        out = _observe(env, directory=DIRECTORY)
        decided = env.db.query(LeaveRequest).filter(LeaveRequest.status.in_(prov.FINAL_DECIDED)).all()
        prov.provenance_for_requests(env.db, decided, prov.Viewer(internal=True, client_ids=frozenset()))
    finally:
        event.remove(engine, "before_cursor_execute", track)
    assert out["observed"] >= 2300
    assert max(biggest) < 2100
    # Idempotent across chunks: a second run records nothing new.
    assert _observe(env, directory=DIRECTORY)["observed"] == 0
