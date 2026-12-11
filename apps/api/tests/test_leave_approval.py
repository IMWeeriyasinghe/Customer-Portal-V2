"""
Team Member Leave Approval (v2.28.0, CP-03) - authority, endpoints, decision
sequence, View-As, write-back guard and notifications.

Synthetic data only; BambooHR is a FakeBamboo (no network). Mail goes to a
recording transport (no delivery).
"""
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_active_view_as_session, get_current_user, get_effective_user
from app.api.v1.leave_approvals import get_leave_approval_bamboo_client
from app.core.config import get_settings
from app.core.db import Base, get_db
from app.integrations.bamboo.client import BambooHRWriteError, BambooHRWriteOutcomeUnknown
from app.integrations.bamboo.time_off import parse_time_off_row
from app.main import app
from app.models import (
    Client,
    Employee,
    EmployeeClientAssignment,
    LeaveRequest,
    LeaveType,
    ManagerEmployeeAssignment,
    User,
    UserClientAssignment,
)
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, CLIENT_WIDE, DIJI_CS, TEAM_SCOPED
from app.models.leave_approval import (
    NOTIFY_BASELINE,
    NOTIFY_PENDING,
    NOTIFY_SENT,
    NOTIFY_SKIPPED,
    STATE_CONFIRMED,
    STATE_FAILED,
    STATE_SUPERSEDED,
    STATE_UNKNOWN,
    LeaveApprovalDecision,
    LeaveApprovalNotification,
)
from app.models.rbac import ROLE_PORTAL_SUPER_ADMINISTRATOR, Role, UserRole
from app.services import leave_approval as svc
from app.services.notifications import leave_approval_notifications as notif

BASE_UPDATED = "2026-12-01T09:00:00Z"


def raw(request_id: str, emp_bamboo: str, *, status="requested", updated=BASE_UPDATED, actions=True) -> dict:
    return {
        "id": request_id,
        "employeeId": emp_bamboo,
        "status": {"status": status, "lastChangedByUserId": "999"},
        "start": "2027-01-10",
        "end": "2027-01-11",
        "created": "2026-12-01T08:00:00Z",
        "updated": updated,
        "type": {"id": "77", "name": "Annual"},
        "amount": {"unit": "days", "amount": "2"},
        "actions": {"approve": actions, "deny": actions, "bypass": actions},
    }


class FakeBamboo:
    """In-memory BambooHR time-off API. POSTs are counted (never retried)."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.posts: list[tuple[str, str, str, bool]] = []
        self.post_error: Exception | None = None
        self.apply_on_unknown = False
        self.confirm = True
        # When True, an applied decision keeps the POSTed manager note (as
        # BambooHR does); False models a read that does not expose notes.
        self.record_note = False
        self.gets: list[str] = []

    def get_time_off_request(self, request_id):
        self.gets.append(str(request_id))
        return self.rows.get(str(request_id))

    def _decide(self, kind, request_id, *, note, bypass):
        self.posts.append((kind, str(request_id), note, bypass))
        if self.post_error is not None:
            if isinstance(self.post_error, BambooHRWriteOutcomeUnknown) and self.apply_on_unknown:
                self._apply(kind, request_id, note)
            raise self.post_error
        if self.confirm:
            self._apply(kind, request_id, note)
        return {}

    def _apply(self, kind, request_id, note=""):
        row = self.rows[str(request_id)]
        if self.record_note:
            row["notes"] = {"employee": "", "manager": note}
        row["status"] = {"status": "approved" if kind == "approve" else "denied", "lastChangedByUserId": "1"}
        row["updated"] = "2026-12-02T10:00:00Z"

    def approve_time_off_request(self, request_id, *, note, bypass):
        return self._decide("approve", request_id, note=note, bypass=bypass)

    def deny_time_off_request(self, request_id, *, note, bypass):
        return self._decide("deny", request_id, note=note, bypass=bypass)


def _user(key):
    return User(entra_object_id=f"{key}-oid", email=f"{key}@example.com", email_normalized=f"{key}@example.com",
                display_name=key.replace("_", " ").title())


@pytest.fixture()
def env(monkeypatch):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()

    acme = Client(name="Acme Corp", name_normalized="acmecorp", source_key="acme")
    beta = Client(name="Beta Logistics", name_normalized="betalogistics", source_key="beta")
    db.add_all([acme, beta])
    db.flush()

    users = {k: _user(k) for k in (
        "super", "portal_admin", "cu_a", "cm_wide_a", "cm_team_a", "cs_a", "cu_b", "nobody")}
    users["portal_admin"].is_portal_admin = True
    db.add_all(users.values())
    db.flush()
    role = Role(key=ROLE_PORTAL_SUPER_ADMINISTRATOR, display_name="Portal Super Administrator")
    db.add(role)
    db.flush()
    db.add(UserRole(user_id=users["super"].id, role_id=role.id, granted_at=datetime.now(UTC)))

    db.add_all([
        UserClientAssignment(user_id=users["cu_a"].id, client_id=acme.id, assignment_type=CLIENT_USER),
        UserClientAssignment(user_id=users["cm_wide_a"].id, client_id=acme.id, assignment_type=CLIENT_MANAGER,
                             manager_scope=CLIENT_WIDE),
        UserClientAssignment(user_id=users["cs_a"].id, client_id=acme.id, assignment_type=DIJI_CS),
        UserClientAssignment(user_id=users["cu_b"].id, client_id=beta.id, assignment_type=CLIENT_USER),
    ])
    team = UserClientAssignment(user_id=users["cm_team_a"].id, client_id=acme.id, assignment_type=CLIENT_MANAGER,
                                manager_scope=TEAM_SCOPED)
    db.add(team)
    db.flush()

    def emp(bid, name, dept, client):
        e = Employee(bamboo_employee_id=bid, first_name=name, last_name="Test", display_name=f"{name} Test",
                     department=dept)
        db.add(e)
        db.flush()
        db.add(EmployeeClientAssignment(employee_id=e.id, client_id=client.id, source_key=f"k{bid}",
                                        status="CURRENT", start_date=date(2024, 1, 1)))
        return e

    emps = {
        "foh1": emp("101", "Nadia", "Operations", acme),
        "foh2": emp("102", "Tharindu", "Support", acme),
        "boh": emp("103", "Kasun", "Dijital Team", acme),
        "unsynced": emp("104", "Ishara", None, acme),
        "beta1": emp("105", "Chamari", "Operations", beta),
    }
    db.add(ManagerEmployeeAssignment(user_client_assignment_id=team.id, employee_id=emps["foh1"].id))
    lt = LeaveType(bamboo_type_id="77", name="Annual", units="days")
    db.add(lt)
    db.flush()

    fake = FakeBamboo()
    requests = {}
    for i, key in enumerate(emps):
        rid = str(500 + i)
        fake.rows[rid] = raw(rid, emps[key].bamboo_employee_id)
        p = parse_time_off_row(fake.rows[rid])
        r = LeaveRequest(
            employee_id=emps[key].id, client_id=None, leave_type_id=lt.id, bamboo_request_id=rid, status=p.status,
            start_date=p.start_date, end_date=p.end_date, amount=p.amount, units=p.units,
            bamboo_created_at=p.created_at, bamboo_updated_at=p.updated_at,
            approve_action=True, bypass_action=True,
            request_version=p.version,
        )
        db.add(r)
        requests[key] = r
    db.commit()

    settings = get_settings().model_copy(update={
        "leave_approval_ui_enabled": True,
        "leave_approval_notifications_enabled": True,
        "bamboo_leave_writeback_enabled": True,
        "bamboo_leave_writeback_test_request_ids": ",".join(r.bamboo_request_id for r in requests.values()),
        "environment": "dev",
        "mail_transport": "null",
        "derived_access_read_enabled": False,
    })

    state = SimpleNamespace(actor=users["cu_a"], effective=None, view_as=None)

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_current_user] = lambda: state.actor
    app.dependency_overrides[get_effective_user] = lambda: state.effective or state.actor
    app.dependency_overrides[get_active_view_as_session] = lambda: state.view_as
    app.dependency_overrides[get_leave_approval_bamboo_client] = lambda: fake

    sent = []

    class RecordingTransport:
        def send(self, message):
            sent.append(message)

    monkeypatch.setattr(notif, "build_transport", lambda _s: RecordingTransport())

    def as_user(key):
        state.actor = users[key]
        state.effective = None
        state.view_as = None
        return TestClient(app)

    yield SimpleNamespace(db=db, users=users, emps=emps, requests=requests, fake=fake, settings=settings,
                          state=state, as_user=as_user, sent=sent, acme=acme, beta=beta)
    app.dependency_overrides.clear()
    db.close()


def _ids(resp):
    return {r["bamboo_request_id"] for r in resp.json()["rows"]}


def _rid(env, key):
    return env.requests[key].bamboo_request_id


# --------------------------------------------------------------------------- #
# Authority matrix                                                            #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("user", "expected"),
    [
        ("super", {"foh1", "foh2", "beta1"}),
        ("cu_a", {"foh1", "foh2"}),
        ("cm_wide_a", {"foh1", "foh2"}),
        ("cm_team_a", {"foh1"}),
        ("cu_b", {"beta1"}),
    ],
)
def test_list_shows_only_authorised_front_of_house_requests(env, user, expected):
    resp = env.as_user(user).get("/api/v1/leave/approvals")
    assert resp.status_code == 200, resp.text
    assert _ids(resp) == {_rid(env, k) for k in expected}
    body = resp.json()
    assert body["is_global"] is (user == "super")
    assert body["page_size"] == 10
    assert all(r["can_act"] for r in body["rows"])


@pytest.mark.parametrize("user", ["portal_admin", "cs_a", "nobody"])
def test_non_approvers_are_refused(env, user):
    c = env.as_user(user)
    assert c.get("/api/v1/leave/approvals").status_code == 403
    rid = env.requests["foh1"].id
    assert c.post(f"/api/v1/leave/approvals/{rid}/decision",
                  json={"decision": "approve", "request_version": "x"}).status_code == 403
    assert c.get("/api/v1/leave/approvals/count").json() == {"enabled": True, "pending": 0, "synthetic_pending": 0}


def test_back_of_house_and_unsynced_are_never_actionable_even_for_super(env):
    c = env.as_user("super")
    for key in ("boh", "unsynced"):
        r = env.requests[key]
        assert c.get(f"/api/v1/leave/approvals/{r.id}").status_code == 404
        resp = c.post(f"/api/v1/leave/approvals/{r.id}/decision",
                      json={"decision": "approve", "request_version": r.request_version})
        assert resp.status_code == 404
    assert env.fake.posts == []


def test_out_of_scope_request_is_404_not_403(env):
    r = env.requests["beta1"]
    assert env.as_user("cu_a").get(f"/api/v1/leave/approvals/{r.id}").status_code == 404
    r2 = env.requests["foh2"]
    assert env.as_user("cm_team_a").get(f"/api/v1/leave/approvals/{r2.id}").status_code == 404


def test_client_filter_cannot_widen_scope(env):
    resp = env.as_user("cu_a").get(f"/api/v1/leave/approvals?client_id={env.beta.id}")
    assert resp.status_code == 200
    assert resp.json()["rows"] == []
    assert [c["name"] for c in resp.json()["clients"]] == ["Acme Corp"]


def test_ended_assignment_removes_authority(env):
    eca = env.db.query(EmployeeClientAssignment).filter_by(employee_id=env.emps["foh2"].id).one()
    eca.status = "CLOSED"
    env.db.commit()
    assert _ids(env.as_user("cu_a").get("/api/v1/leave/approvals")) == {_rid(env, "foh1")}


# --------------------------------------------------------------------------- #
# Flags                                                                       #
# --------------------------------------------------------------------------- #
def test_ui_flag_off_hides_everything(env):
    env.settings.leave_approval_ui_enabled = False
    c = env.as_user("cu_a")
    assert c.get("/api/v1/leave/approvals").status_code == 404
    assert c.get("/api/v1/leave/approvals/count").json() == {
        "enabled": False, "pending": 0, "synthetic_pending": 0}
    rid = env.requests["foh1"].id
    assert c.post(f"/api/v1/leave/approvals/{rid}/decision",
                  json={"decision": "approve", "request_version": "x"}).status_code == 404
    assert c.get("/api/v1/config").json()["leave_approval_ui_enabled"] is False


def test_public_config_exposes_ui_flag(env):
    assert env.as_user("cu_a").get("/api/v1/config").json()["leave_approval_ui_enabled"] is True


def test_writeback_disabled_refuses_before_any_bamboo_call(env):
    env.settings.bamboo_leave_writeback_enabled = False
    r = env.requests["foh1"]
    resp = env.as_user("cu_a").post(f"/api/v1/leave/approvals/{r.id}/decision",
                                    json={"decision": "approve", "request_version": r.request_version})
    assert resp.status_code == 409
    assert resp.json()["detail"]["error_code"] == "writeback_disabled"
    assert env.fake.posts == []
    assert env.db.query(LeaveApprovalDecision).count() == 0


def test_non_prod_refuses_request_not_in_test_list(env):
    env.settings.bamboo_leave_writeback_test_request_ids = "999999"
    r = env.requests["foh1"]
    resp = env.as_user("cu_a").post(f"/api/v1/leave/approvals/{r.id}/decision",
                                    json={"decision": "approve", "request_version": r.request_version})
    assert resp.status_code == 409
    assert resp.json()["detail"]["error_code"] == "writeback_not_permitted_for_request"
    assert env.fake.posts == []


def test_writeback_guard_rules():
    s = get_settings().model_copy(update={"bamboo_leave_writeback_enabled": True,
                                          "bamboo_leave_writeback_test_request_ids": ""})
    s.environment = "prod"
    assert svc.writeback_refusal(s, "1") is None
    s.bamboo_leave_writeback_test_request_ids = "2"
    assert svc.writeback_refusal(s, "1") == "writeback_not_permitted_for_request"
    assert svc.writeback_refusal(s, "2") is None
    s.environment = "uat"
    s.bamboo_leave_writeback_test_request_ids = ""
    assert svc.writeback_refusal(s, "1") == "writeback_not_permitted_for_request"


# --------------------------------------------------------------------------- #
# Decision sequence                                                           #
# --------------------------------------------------------------------------- #
def _decide(env, user, key, decision="approve", version=None, note=None):
    r = env.requests[key]
    body = {"decision": decision, "request_version": version or r.request_version}
    if note:
        body["note"] = note
    return env.as_user(user).post(f"/api/v1/leave/approvals/{r.id}/decision", json=body)


def test_approve_happy_path_posts_once_with_bypass_and_confirms(env):
    resp = _decide(env, "cu_a", "foh1", note="Enjoy")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == STATE_CONFIRMED
    assert body["request"]["display_status"] == "approved"
    assert body["request"]["decision"]["source"] == "portal"
    assert len(env.fake.posts) == 1
    kind, rid, note, bypass = env.fake.posts[0]
    assert (kind, rid, bypass) == ("approve", _rid(env, "foh1"), True)
    assert "Enjoy" in note
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.state == STATE_CONFIRMED and row.active_key is None
    assert row.actor_user_id == env.users["cu_a"].id


def test_reject_uses_denials_endpoint(env):
    resp = _decide(env, "cm_wide_a", "foh2", decision="reject")
    assert resp.status_code == 200, resp.text
    assert env.fake.posts[0][0] == "deny"
    assert resp.json()["request"]["display_status"] == "rejected"


def test_super_admin_can_decide_any_client(env):
    assert _decide(env, "super", "beta1").status_code == 200


def test_already_handled_in_bamboo_is_superseded_and_never_posted(env):
    env.fake.rows[_rid(env, "foh1")]["status"]["status"] = "approved"
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 409
    assert resp.json()["detail"]["error_code"] == "already_handled"
    assert env.fake.posts == []
    assert env.db.query(LeaveApprovalDecision).one().state == STATE_SUPERSEDED


def test_changed_request_version_is_refused(env):
    env.fake.rows[_rid(env, "foh1")]["updated"] = "2026-12-05T00:00:00Z"
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 409
    assert resp.json()["detail"]["error_code"] == "request_changed"
    assert env.fake.posts == []


def test_integration_without_actions_fails_not_authorised(env):
    env.fake.rows[_rid(env, "foh1")]["actions"] = {"approve": False, "deny": False, "bypass": False}
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 409
    assert resp.json()["detail"]["error_code"] == "integration_not_authorised"
    assert env.fake.posts == []
    assert env.db.query(LeaveApprovalDecision).one().state == STATE_FAILED


def test_write_error_fails_and_allows_a_new_attempt(env):
    env.fake.post_error = BambooHRWriteError("forbidden", status_code=403)
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 502
    assert resp.json()["detail"]["request"]["display_status"] == "submission_failed"
    env.fake.post_error = None
    assert _decide(env, "cu_a", "foh1").status_code == 200
    assert len(env.fake.posts) == 2


def test_write_conflict_rereads_bamboo(env):
    env.fake.post_error = BambooHRWriteError("conflict", status_code=409)
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 409
    assert resp.json()["detail"]["error_code"] == "already_handled"


def test_outcome_unknown_is_never_retried_and_check_status_resolves(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    env.fake.apply_on_unknown = True
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 202
    assert resp.json()["state"] == STATE_UNKNOWN
    assert resp.json()["request"]["display_status"] == "confirmation_pending"
    assert len(env.fake.posts) == 1
    # A second submit while unknown is blocked - no second POST.
    again = _decide(env, "cu_a", "foh1")
    assert again.status_code == 409
    assert len(env.fake.posts) == 1
    r = env.requests["foh1"]
    check = env.as_user("cu_a").post(f"/api/v1/leave/approvals/{r.id}/check-status")
    assert check.status_code == 200, check.text
    assert check.json()["display_status"] == "approved"
    row = env.db.query(LeaveApprovalDecision).one()
    # Outcome confirmed; the actor is NOT (no 2xx, no portal reference seen).
    assert row.state == STATE_CONFIRMED
    assert row.actor_attribution == "unconfirmed"
    d = check.json()["decision"]
    assert d["outcome_confirmed"] is True and d["actor_confirmed"] is False
    assert d["source"] == "bamboohr_sync" and d["actor_name"] is None and d["portal_attempted"] is True


def test_unconfirmed_post_stays_confirmation_pending(env):
    env.fake.confirm = False
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 202
    assert resp.json()["request"]["display_status"] == "confirmation_pending"


def test_decision_elsewhere_is_never_attributed_to_portal_user(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    # Decided natively as DENIED (not the portal's intended approval).
    env.fake.rows[_rid(env, "foh1")]["status"]["status"] = "denied"
    r = env.requests["foh1"]
    check = env.as_user("cu_a").post(f"/api/v1/leave/approvals/{r.id}/check-status").json()
    assert check["decision"]["source"] == "bamboohr_sync"
    assert env.db.query(LeaveApprovalDecision).one().state == STATE_SUPERSEDED


def test_every_transition_is_audited(env):
    from app.models import AuditEvent

    _decide(env, "cu_a", "foh1")
    actions = {a for (a,) in env.db.query(AuditEvent.action).all()}
    assert {"leave_approval.submitting", "leave_approval.confirmed"} <= actions


def test_invalid_payload_is_422(env):
    r = env.requests["foh1"]
    c = env.as_user("cu_a")
    assert c.post(f"/api/v1/leave/approvals/{r.id}/decision",
                  json={"decision": "maybe", "request_version": "x"}).status_code == 422
    assert c.post(f"/api/v1/leave/approvals/{r.id}/decision",
                  json={"decision": "approve", "request_version": "x", "note": "n" * 501}).status_code == 422


# --------------------------------------------------------------------------- #
# View-As                                                                     #
# --------------------------------------------------------------------------- #
def test_view_as_is_read_only(env):
    c = env.as_user("super")
    env.state.effective = env.users["cu_a"]
    env.state.view_as = SimpleNamespace(id="s", target_kind="provisioned")
    body = c.get("/api/v1/leave/approvals").json()
    assert body["read_only"] is True
    assert _ids_from(body) == {_rid(env, "foh1"), _rid(env, "foh2")}
    assert not any(r["can_act"] for r in body["rows"])
    rid = env.requests["foh1"].id
    resp = c.post(f"/api/v1/leave/approvals/{rid}/decision",
                  json={"decision": "approve", "request_version": env.requests["foh1"].request_version})
    assert resp.status_code == 403
    assert c.post(f"/api/v1/leave/approvals/{rid}/check-status").status_code == 403
    assert c.get("/api/v1/leave/approvals/count").json()["pending"] == 0
    assert env.fake.posts == []


def _ids_from(body):
    return {r["bamboo_request_id"] for r in body["rows"]}


# --------------------------------------------------------------------------- #
# Count, summary, pagination, filters                                         #
# --------------------------------------------------------------------------- #
def test_count_excludes_in_flight(env):
    c = env.as_user("cu_a")
    assert c.get("/api/v1/leave/approvals/count").json() == {"enabled": True, "pending": 2, "synthetic_pending": 0}
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    assert env.as_user("cu_a").get("/api/v1/leave/approvals/count").json()["pending"] == 1


def test_summary_counts_and_status_filters(env):
    _decide(env, "cu_a", "foh1")
    body = env.as_user("cu_a").get("/api/v1/leave/approvals").json()
    assert body["summary"]["pending"] == 1
    assert body["summary"]["approved"] == 1
    assert body["summary"]["history_window_days"] == 90
    approved = env.as_user("cu_a").get("/api/v1/leave/approvals?status=approved").json()
    assert _ids_from(approved) == {_rid(env, "foh1")}
    old = env.requests["foh1"]
    old.bamboo_updated_at = datetime.now(UTC) - timedelta(days=120)
    env.db.commit()
    assert env.as_user("cu_a").get("/api/v1/leave/approvals?status=approved").json()["rows"] == []


def test_pagination_is_ten_per_page(env):
    lt = env.db.query(LeaveType).one()
    for i in range(12):
        env.db.add(LeaveRequest(employee_id=env.emps["foh2"].id, leave_type_id=lt.id,
                                bamboo_request_id=f"9{i:03d}",
                                status="requested", start_date=date(2027, 2, 1 + i), end_date=date(2027, 2, 1 + i),
                                amount=1, units="days", request_version="v"))
    env.db.commit()
    c = env.as_user("cu_a")
    p1 = c.get("/api/v1/leave/approvals").json()
    p2 = c.get("/api/v1/leave/approvals?page=2").json()
    assert p1["total"] == 14 and len(p1["rows"]) == 10 and len(p2["rows"]) == 4


def test_search_filter(env):
    body = env.as_user("cu_a").get("/api/v1/leave/approvals?q=nadia").json()
    assert _ids_from(body) == {_rid(env, "foh1")}


# --------------------------------------------------------------------------- #
# /me                                                                         #
# --------------------------------------------------------------------------- #
def test_can_approve_leave_capability(env):
    assert svc.can_approve_leave(env.db, env.users["cu_a"], env.settings) is True
    assert svc.can_approve_leave(env.db, env.users["super"], env.settings) is True
    assert svc.can_approve_leave(env.db, env.users["portal_admin"], env.settings) is False
    assert svc.can_approve_leave(env.db, env.users["cs_a"], env.settings) is False
    env.settings.leave_approval_ui_enabled = False
    assert svc.can_approve_leave(env.db, env.users["cu_a"], env.settings) is False


# --------------------------------------------------------------------------- #
# Notifications                                                               #
# --------------------------------------------------------------------------- #
def _queue(env):
    result = notif.queue_leave_approval_notifications(env.db, env.settings)
    env.db.commit()
    return result


def test_first_run_records_baseline_and_sends_nothing(env):
    result = _queue(env)
    assert result.status == "baseline_established"
    assert result.baseline > 0
    assert env.db.query(LeaveApprovalNotification).filter_by(status=NOTIFY_PENDING).count() == 0
    notif.process_leave_approval_notifications(env.db, env.settings)
    assert env.sent == []


def _new_request(env, key="foh2", rid="7001", *, allowlisted=True):
    # v2.31.0: in DEV an email is only actionable (and therefore sent) for a
    # request on the write-back allowlist - model an allowlisted test request.
    if allowlisted:
        env.settings.bamboo_leave_writeback_test_request_ids += f",{rid}"
    lt = env.db.query(LeaveType).one()
    r = LeaveRequest(employee_id=env.emps[key].id, leave_type_id=lt.id, bamboo_request_id=rid, status="requested",
                     start_date=date(2027, 3, 1), end_date=date(2027, 3, 2), amount=2, units="days",
                     request_version="v1")
    env.db.add(r)
    env.db.commit()
    return r


def test_new_request_notifies_customer_approvers_not_super(env):
    _queue(env)
    r = _new_request(env)
    result = _queue(env)
    assert result.queued == 2  # cu_a + cm_wide_a (the team manager covers foh1 only)
    recipients = {
        n.recipient_user_id
        for n in env.db.query(LeaveApprovalNotification).filter_by(leave_request_id=r.id, status=NOTIFY_PENDING)
    }
    assert env.users["super"].id not in recipients
    assert env.users["cs_a"].id not in recipients
    assert env.users["portal_admin"].id not in recipients


def test_delivery_sends_once_with_subject_and_link(env):
    _queue(env)
    r = _new_request(env)
    _queue(env)
    result = notif.process_leave_approval_notifications(env.db, env.settings)
    assert result.sent == len(env.sent) > 0
    msg = env.sent[0]
    assert msg.subject.endswith(notif.SUBJECT)
    assert notif.SUBJECT == "Customer Portal | New Leave Request Awaiting Approval"
    assert f"/leave?tab=approvals&request={r.id}" in (msg.html_body + msg.text_body)
    assert notif.process_leave_approval_notifications(env.db, env.settings).sent == 0


def test_delivery_revalidates_and_skips_handled_requests(env):
    _queue(env)
    r = _new_request(env)
    _queue(env)
    r.status = "approved"
    env.db.commit()
    result = notif.process_leave_approval_notifications(env.db, env.settings)
    assert result.sent == 0
    assert env.sent == []
    statuses = {n.status for n in env.db.query(LeaveApprovalNotification).filter_by(leave_request_id=r.id)}
    assert statuses <= {NOTIFY_SKIPPED, "obsolete"}


def test_notifications_flag_off_gates_queue_and_delivery(env):
    _queue(env)
    _new_request(env)
    env.settings.leave_approval_notifications_enabled = False
    assert _queue(env).queued == 0
    assert notif.process_leave_approval_notifications(env.db, env.settings).processed == 0


def test_ui_flag_off_holds_customer_emails_without_touching_queue_rows(env):
    """No approval page -> no actionable email linking to it. Queued rows are
    held (still pending), then revalidated and sent once the page is back."""
    _queue(env)  # baseline
    r = _new_request(env)
    assert _queue(env).queued > 0
    env.settings.leave_approval_ui_enabled = False
    assert notif.emails_effective(env.settings) is False
    assert notif.process_leave_approval_notifications(env.db, env.settings).processed == 0
    assert env.sent == []
    _new_request(env, key="foh1", rid="7003")
    assert _queue(env).queued == 0
    pending = env.db.query(LeaveApprovalNotification).filter_by(leave_request_id=r.id, status=NOTIFY_PENDING)
    assert pending.count() > 0
    env.settings.leave_approval_ui_enabled = True
    assert notif.process_leave_approval_notifications(env.db, env.settings).sent > 0


def test_effective_flag_combinations(env):
    for ui, notify, expected in [
        (False, False, False),
        (False, True, False),
        (True, False, False),
        (True, True, True),
    ]:
        env.settings.leave_approval_ui_enabled = ui
        env.settings.leave_approval_notifications_enabled = notify
        assert notif.emails_effective(env.settings) is expected
    # Notifications off never disables the page or an authorised write-back decision.
    env.settings.leave_approval_ui_enabled = True
    env.settings.leave_approval_notifications_enabled = False
    assert env.as_user("cu_a").get("/api/v1/leave/approvals/count").json()["enabled"] is True
    assert _decide(env, "cu_a", "foh1").status_code == 200


def test_baseline_rows_are_never_sent(env):
    _queue(env)
    notif.process_leave_approval_notifications(env.db, env.settings)
    assert env.db.query(LeaveApprovalNotification).filter_by(status=NOTIFY_SENT).count() == 0
    assert env.db.query(LeaveApprovalNotification).filter_by(status=NOTIFY_BASELINE).count() > 0


def test_back_of_house_requests_never_notify(env):
    _queue(env)
    r = _new_request(env, key="boh", rid="7002")
    _queue(env)
    assert env.db.query(LeaveApprovalNotification).filter_by(leave_request_id=r.id).count() == 0


# --------------------------------------------------------------------------- #
# Discovery parsing / stale guard                                             #
# --------------------------------------------------------------------------- #
def test_request_version_changes_with_state():
    a = parse_time_off_row(raw("1", "1"))
    b = parse_time_off_row(raw("1", "1", updated="2026-12-03T00:00:00Z"))
    c = parse_time_off_row(raw("1", "1", status="approved"))
    assert len({a.version, b.version, c.version}) == 3
    assert a.approve_action is True and a.bypass_action is True


def test_live_refresh_never_applies_older_data(env):
    r = env.requests["foh1"]
    older = parse_time_off_row(raw(r.bamboo_request_id, "101", status="approved", updated="2026-11-01T00:00:00Z"))
    svc.apply_live_to_request(r, older)
    assert r.status == "requested"


def test_repository_upsert_never_overwrites_with_older_bamboo_data(env):
    from app.repositories.leave import upsert_leave_request

    r = env.requests["foh1"]
    kwargs = dict(bamboo_request_id=r.bamboo_request_id, employee_id=r.employee_id, client_id=None,
                  leave_type_id=r.leave_type_id, start_date=r.start_date, end_date=r.end_date, amount=2,
                  units="days")
    upsert_leave_request(env.db, status="approved", bamboo_updated_at=datetime(2026, 11, 1, tzinfo=UTC), **kwargs)
    assert r.status == "requested"
    upsert_leave_request(env.db, status="approved", bamboo_updated_at=datetime(2026, 12, 9, tzinfo=UTC), **kwargs)
    assert r.status == "approved"


# --------------------------------------------------------------------------- #
# R2 review: scope, attribution, reconciliation, client column, flags        #
# --------------------------------------------------------------------------- #
def test_client_a_user_cannot_see_or_act_on_client_b_and_bamboo_is_never_called(env):
    r = env.requests["beta1"]
    c = env.as_user("cu_a")
    assert c.get(f"/api/v1/leave/approvals/{r.id}").status_code == 404
    resp = c.post(f"/api/v1/leave/approvals/{r.id}/decision",
                  json={"decision": "approve", "request_version": r.request_version})
    assert resp.status_code == 404
    assert c.post(f"/api/v1/leave/approvals/{r.id}/check-status").status_code == 404
    assert env.fake.posts == [] and env.fake.gets == []
    assert env.db.query(LeaveApprovalDecision).count() == 0


def test_super_admin_back_of_house_never_reaches_bamboo(env):
    c = env.as_user("super")
    r = env.requests["boh"]
    assert c.post(f"/api/v1/leave/approvals/{r.id}/check-status").status_code == 404
    assert c.post(f"/api/v1/leave/approvals/{r.id}/decision",
                  json={"decision": "reject", "request_version": r.request_version}).status_code == 404
    assert env.fake.posts == [] and env.fake.gets == []
    assert _rid(env, "boh") not in _ids(c.get("/api/v1/leave/approvals?status=all"))


def test_view_as_super_cannot_act_even_on_own_authority(env):
    c = env.as_user("super")
    env.state.effective = env.users["super"]
    env.state.view_as = SimpleNamespace(id="s", target_kind="provisioned")
    r = env.requests["beta1"]
    assert c.post(f"/api/v1/leave/approvals/{r.id}/decision",
                  json={"decision": "approve", "request_version": r.request_version}).status_code == 403
    assert env.fake.posts == [] and env.fake.gets == []


def test_definitive_2xx_attributes_actor_to_portal(env):
    body = _decide(env, "cu_a", "foh1").json()
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.actor_attribution == "portal" and row.bamboo_http_status == 200
    assert body["request"]["decision"]["actor_confirmed"] is True
    assert body["request"]["decision"]["actor_name"] == "Cu A"
    # The unique portal reference travels in the manager note.
    assert svc.portal_reference(row) in env.fake.posts[0][2]


def test_matching_status_after_unknown_is_not_attributed_even_if_integration_user_changed_it(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    # Approved natively; lastChangedByUserId even equals an integration-like id.
    row = env.fake.rows[_rid(env, "foh1")]
    row["status"] = {"status": "approved", "lastChangedByUserId": "1"}
    row["updated"] = "2026-12-03T10:00:00Z"
    r = env.requests["foh1"]
    d = env.as_user("cu_a").post(f"/api/v1/leave/approvals/{r.id}/check-status").json()["decision"]
    assert d["source"] == "bamboohr_sync" and d["actor_confirmed"] is False and d["outcome_confirmed"] is True
    assert env.db.query(LeaveApprovalDecision).one().actor_attribution == "unconfirmed"


def test_unknown_with_portal_reference_in_manager_note_is_attributed(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    env.fake.apply_on_unknown = True
    env.fake.record_note = True
    _decide(env, "cu_a", "foh1")
    r = env.requests["foh1"]
    d = env.as_user("cu_a").post(f"/api/v1/leave/approvals/{r.id}/check-status").json()["decision"]
    assert d["source"] == "portal" and d["actor_confirmed"] is True
    assert env.db.query(LeaveApprovalDecision).one().actor_attribution == "portal"


def test_other_decisions_note_reference_is_not_evidence(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    row = env.fake.rows[_rid(env, "foh1")]
    row["status"] = {"status": "approved", "lastChangedByUserId": "1"}
    row["notes"] = {"manager": "Approved in the Customer Portal by Someone. Ref CP-000000000000"}
    r = env.requests["foh1"]
    env.as_user("cu_a").post(f"/api/v1/leave/approvals/{r.id}/check-status")
    assert env.db.query(LeaveApprovalDecision).one().actor_attribution == "unconfirmed"


def _age(env, minutes_since_decision, minutes_since_read=None):
    row = env.db.query(LeaveApprovalDecision).one()
    now = datetime.now(UTC)
    row.decided_at = now - timedelta(minutes=minutes_since_decision)
    if minutes_since_read is not None and row.last_pending_read_at is not None:
        row.last_pending_read_at = now - timedelta(minutes=minutes_since_read)
    env.db.commit()
    return row


def _check(env, key="foh1"):
    r = env.requests[key]
    return env.as_user("cu_a").post(f"/api/v1/leave/approvals/{r.id}/check-status")


def test_one_immediate_pending_read_never_unblocks_a_new_submission(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    assert _check(env).json()["display_status"] == "confirmation_pending"
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.state == STATE_UNKNOWN and row.pending_reads == 1
    env.fake.post_error = None
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 409 and resp.json()["detail"]["error_code"] == "decision_in_progress"
    assert len(env.fake.posts) == 1


def test_unknown_fails_only_after_quiet_period_spaced_reads_and_a_sync_read(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    # Many spaced live reads well past the quiet period - still no sync read.
    for _ in range(4):
        _age(env, 120, minutes_since_read=10)
        _check(env)
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.state == STATE_UNKNOWN and row.pending_reads >= 3 and row.pending_sync_reads == 0
    # A later sync run independently observes the same pending version.
    _age(env, 120, minutes_since_read=10)
    svc.reconcile_open_decisions(env.db)
    env.db.commit()
    assert row.state == STATE_FAILED and row.error_category == "not_applied" and row.active_key is None
    env.fake.post_error = None
    assert _decide(env, "cu_a", "foh1").status_code == 200
    assert len(env.fake.posts) == 2


def test_unknown_reads_too_close_together_or_too_early_do_not_fail(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    for _ in range(5):  # back-to-back reads count once
        _check(env)
    svc.reconcile_open_decisions(env.db)
    env.db.commit()
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.pending_reads == 1 and row.pending_sync_reads == 1
    # Spaced reads but still inside the quiet period.
    for _ in range(3):
        _age(env, 5, minutes_since_read=10)
        _check(env)
    assert row.state == STATE_UNKNOWN


def test_changed_version_while_pending_restarts_the_count(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    for _ in range(3):
        _age(env, 120, minutes_since_read=10)
        _check(env)
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.pending_reads == 3
    env.fake.rows[_rid(env, "foh1")]["updated"] = "2026-12-04T00:00:00Z"
    _age(env, 120, minutes_since_read=10)
    _check(env)
    assert row.pending_reads == 1 and row.state == STATE_UNKNOWN


def test_sync_settles_native_decision_as_superseded(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    r = env.requests["foh1"]
    r.status = "denied"
    env.db.commit()
    counts = svc.reconcile_open_decisions(env.db)
    env.db.commit()
    row = env.db.query(LeaveApprovalDecision).one()
    assert counts["superseded"] == 1 and row.state == STATE_SUPERSEDED and row.actor_attribution == ""
    d = env.as_user("cu_a").get(f"/api/v1/leave/approvals/{r.id}").json()["decision"]
    assert d["source"] == "bamboohr_sync" and d["actor_name"] is None


def test_sync_matching_status_after_unknown_is_unconfirmed(env):
    env.fake.post_error = BambooHRWriteOutcomeUnknown("timeout")
    _decide(env, "cu_a", "foh1")
    env.requests["foh1"].status = "approved"
    env.db.commit()
    svc.reconcile_open_decisions(env.db)
    env.db.commit()
    row = env.db.query(LeaveApprovalDecision).one()
    assert row.state == STATE_CONFIRMED and row.actor_attribution == "unconfirmed"


def test_native_bamboo_decision_without_ledger_is_unaffected(env):
    r = env.requests["foh2"]
    r.status = "approved"
    env.db.commit()
    d = env.as_user("cu_a").get(f"/api/v1/leave/approvals/{r.id}").json()
    assert d["can_act"] is False
    assert d["decision"]["source"] == "bamboohr_sync" and d["decision"]["portal_attempted"] is False


def test_second_decision_after_confirmation_never_posts_again(env):
    assert _decide(env, "cu_a", "foh1").status_code == 200
    resp = _decide(env, "cm_wide_a", "foh1", decision="reject")
    assert resp.status_code == 409 and resp.json()["detail"]["error_code"] == "already_handled"
    assert len(env.fake.posts) == 1


def test_concurrent_reservation_admits_exactly_one(env):
    r = env.requests["foh1"]
    kwargs = dict(request=r, client_id=env.acme.id, authority_kind="client_user", decision="approve",
                  note="", request_version=r.request_version)
    svc.reserve_decision(env.db, actor=env.users["cu_a"], **kwargs)
    with pytest.raises(svc.DecisionError) as exc:
        svc.reserve_decision(env.db, actor=env.users["cm_wide_a"], **kwargs)
    assert exc.value.http_status == 409 and exc.value.code == "decision_in_progress"


def test_non_prod_with_empty_test_list_refuses_every_write(env):
    env.settings.environment = "uat"
    env.settings.bamboo_leave_writeback_test_request_ids = ""
    resp = _decide(env, "cu_a", "foh1")
    assert resp.status_code == 409
    assert resp.json()["detail"]["error_code"] == "writeback_not_permitted_for_request"
    assert env.fake.posts == [] and env.fake.gets == []


def test_notification_and_writeback_flags_are_independent(env):
    env.settings.leave_approval_notifications_enabled = False
    assert _decide(env, "cu_a", "foh1").status_code == 200
    assert notif.queue_leave_approval_notifications(env.db, env.settings).status == "disabled"
    env.settings.leave_approval_notifications_enabled = True
    env.settings.bamboo_leave_writeback_enabled = False
    # v2.31.0: with write-back off no approval can be made, so no (non-actionable)
    # email is queued - and no baseline is consumed until it can be.
    assert notif.queue_leave_approval_notifications(env.db, env.settings).status == "disabled"
    assert _decide(env, "cu_a", "foh2").json()["detail"]["error_code"] == "writeback_disabled"
    env.settings.bamboo_leave_writeback_enabled = True
    assert notif.queue_leave_approval_notifications(env.db, env.settings).status == "baseline_established"


def test_recipient_is_revalidated_before_send(env):
    notif.queue_leave_approval_notifications(env.db, env.settings)  # baseline
    env.settings.bamboo_leave_writeback_test_request_ids += ",900"
    env.db.add(LeaveRequest(
        employee_id=env.emps["foh2"].id, leave_type_id=env.requests["foh2"].leave_type_id,
        bamboo_request_id="900", status="requested", start_date=date(2027, 2, 1), end_date=date(2027, 2, 1),
        amount=1, units="days", request_version="v900"))
    env.db.commit()
    notif.queue_leave_approval_notifications(env.db, env.settings)
    env.db.commit()
    # cu_a loses the relationship between queueing and delivery.
    a = env.db.query(UserClientAssignment).filter_by(user_id=env.users["cu_a"].id).one()
    a.status = "ENDED"
    env.db.commit()
    notif.process_leave_approval_notifications(env.db, env.settings)
    rows = env.db.query(LeaveApprovalNotification).filter_by(recipient_user_id=env.users["cu_a"].id,
                                                             request_version="v900").all()
    assert rows and all(n.status == NOTIFY_SKIPPED and n.last_error == "recipient_not_authorised" for n in rows)
    assert all(m.to != "cu_a@example.com" for m in env.sent)


def _add_current(env, emp_key, client):
    env.db.add(EmployeeClientAssignment(employee_id=env.emps[emp_key].id, client_id=client.id,
                                        source_key=f"multi-{emp_key}", status="CURRENT",
                                        start_date=date(2024, 6, 1)))
    env.db.commit()


def test_client_column_resolves_from_current_assignments_when_request_client_is_null(env):
    assert env.requests["foh1"].client_id is None
    rows = {r["bamboo_request_id"]: r for r in env.as_user("super").get("/api/v1/leave/approvals").json()["rows"]}
    assert rows[_rid(env, "foh1")]["client"]["name"] == "Acme Corp"
    assert rows[_rid(env, "beta1")]["client"]["name"] == "Beta Logistics"
    detail = env.as_user("super").get(f"/api/v1/leave/approvals/{env.requests['foh1'].id}").json()
    assert [c["name"] for c in detail["clients"]] == ["Acme Corp"]


def test_multi_client_employee_shows_only_authorised_clients(env):
    _add_current(env, "foh1", env.beta)
    rid = env.requests["foh1"].id

    def names(user):
        return [c["name"] for c in env.as_user(user).get(f"/api/v1/leave/approvals/{rid}").json()["clients"]]

    assert names("super") == ["Acme Corp", "Beta Logistics"]
    assert names("cu_a") == ["Acme Corp"]
    assert names("cu_b") == ["Beta Logistics"]
    assert env.as_user("cu_b").get(f"/api/v1/leave/approvals/{rid}").json()["client"]["name"] == "Beta Logistics"
    env.db.refresh(env.requests["foh1"])
    assert env.requests["foh1"].client_id is None  # never invented


def test_ended_client_assignment_is_not_shown(env):
    _add_current(env, "foh1", env.beta)
    eca = env.db.query(EmployeeClientAssignment).filter_by(source_key="multi-foh1").one()
    eca.status = "CLOSED"
    env.db.commit()
    rid = env.requests["foh1"].id
    assert [c["name"] for c in env.as_user("super").get(f"/api/v1/leave/approvals/{rid}").json()["clients"]] == [
        "Acme Corp"]


def test_manager_note_reference_survives_truncation(env):
    row = SimpleNamespace(correlation_id="0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0")
    note = svc._manager_note(env.users["cu_a"], "approve", "client_user", "Acme", "x" * 2000,
                             svc.portal_reference(row))
    assert len(note) <= 1024 and note.endswith(" Ref CP-0F1E2D3C4B5A")


def test_manager_note_is_professional_and_exposes_no_internal_identifiers(env):
    row = SimpleNamespace(correlation_id="0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0")
    user = env.users["cu_a"]
    note = svc._manager_note(user, "reject", "portal_super_administrator", "Acme Corp", "Clashes with go-live.",
                             svc.portal_reference(row))
    assert note.startswith("Rejected in the Customer Portal by ")
    assert "(Acme Corp). Clashes with go-live. Ref CP-0F1E2D3C4B5A" in note
    for internal in ("super", "administrator", "client_user", str(user.id), row.correlation_id, "Portal ref"):
        assert internal not in note
