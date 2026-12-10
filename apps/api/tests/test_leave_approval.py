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

    def get_time_off_request(self, request_id):
        return self.rows.get(str(request_id))

    def _decide(self, kind, request_id, *, note, bypass):
        self.posts.append((kind, str(request_id), note, bypass))
        if self.post_error is not None:
            if isinstance(self.post_error, BambooHRWriteOutcomeUnknown) and self.apply_on_unknown:
                self._apply(kind, request_id)
            raise self.post_error
        if self.confirm:
            self._apply(kind, request_id)
        return {}

    def _apply(self, kind, request_id):
        row = self.rows[str(request_id)]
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
    assert c.get("/api/v1/leave/approvals/count").json() == {"enabled": True, "pending": 0}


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
    assert c.get("/api/v1/leave/approvals/count").json() == {"enabled": False, "pending": 0}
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
    assert env.db.query(LeaveApprovalDecision).one().state == STATE_CONFIRMED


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
    assert check["decision"]["source"] == "bamboohr"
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
    assert c.get("/api/v1/leave/approvals/count").json() == {"enabled": True, "pending": 2}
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


def _new_request(env, key="foh2", rid="7001"):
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
    assert notif.SUBJECT == "Customer Portal — Team Member Leave Approval Required"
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
