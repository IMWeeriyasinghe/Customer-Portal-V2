"""
Team Member Leave Approval v2.31.0: nav badge scoping, in-app notifications
(baseline, dedupe, lifecycle, revalidation, read state, View-As), email
(subject, greeting, escaping, link, suppression when no approval is
possible, failure handling) and the leave.approve_all delegation guard.

Synthetic data only; BambooHR is the FakeBamboo from test_leave_approval and
mail goes to a recording transport (no network).
"""

import html
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.models import EmployeeClientAssignment, LeaveRequest, LeaveType, UserClientAssignment
from app.models.assignment import CLIENT_USER
from app.models.leave_approval import (
    EMAIL_STATUS_LABELS,
    NOTIFY_FAILED,
    NOTIFY_PENDING,
    NOTIFY_SENT,
    NOTIFY_SKIPPED,
    LeaveApprovalInboxItem,
    LeaveApprovalNotification,
)
from app.models.rbac import (
    PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW,
    PERM_LEAVE_APPROVE_ALL,
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    Role,
    UserRole,
)
from app.services import permissions as perms_svc
from app.services.notifications import leave_approval_inbox as inbox
from app.services.notifications import leave_approval_notifications as notif
from tests import test_leave_approval as base


@pytest.fixture()
def env(monkeypatch):
    yield from base.env.__wrapped__(monkeypatch)


COUNT = "/api/v1/leave/approvals/count"
LIST = "/api/v1/leave/notifications"
READ = "/api/v1/leave/notifications/read"


def _sync(env):
    result = inbox.sync_leave_approval_inbox(env.db, env.settings)
    env.db.commit()
    return result


def _new(env, key="foh2", rid="7101", version="v1"):
    lt = env.db.query(LeaveType).one()
    r = LeaveRequest(
        employee_id=env.emps[key].id,
        leave_type_id=lt.id,
        bamboo_request_id=rid,
        status="requested",
        start_date=date(2027, 4, 5),
        end_date=date(2027, 4, 6),
        amount=2,
        units="days",
        request_version=version,
    )
    env.db.add(r)
    env.db.commit()
    env.settings.bamboo_leave_writeback_test_request_ids += f",{rid}"
    return r


def _items(env, user, request=None):
    q = env.db.query(LeaveApprovalInboxItem).filter_by(recipient_user_id=env.users[user].id)
    if request is not None:
        q = q.filter_by(leave_request_id=request.id)
    return q.all()


def _view_as(env, operator, target):
    c = env.as_user(operator)
    env.state.effective = env.users[target]
    env.state.view_as = SimpleNamespace(id="s", target_kind="provisioned")
    return c


# --------------------------------------------------------------------------- #
# 1. Nav badge (GET /leave/approvals/count)                                   #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("user", "expected"),
    [
        ("super", 3),  # global eligible Front of House: foh1, foh2, beta1
        ("cu_a", 2),
        ("cm_wide_a", 2),
        ("cm_team_a", 1),  # team scope: foh1 only
        ("cu_b", 1),
        ("portal_admin", 0),  # ordinary Portal Administrator decides nothing
        ("cs_a", 0),  # Diji CS
        ("nobody", 0),
    ],
)
def test_badge_counts_only_requests_the_user_can_decide(env, user, expected):
    assert env.as_user(user).get(COUNT).json()["pending"] == expected


def test_badge_excludes_org_wide_viewer(env):
    role = Role(key=ROLE_ORG_WIDE_VIEWER, display_name="Organisation-wide Viewer")
    env.db.add(role)
    env.db.flush()
    env.db.add(UserRole(user_id=env.users["nobody"].id, role_id=role.id, granted_at=datetime.now(UTC)))
    env.db.commit()
    assert env.as_user("nobody").get(COUNT).json()["pending"] == 0


def test_badge_unions_clients_without_duplicates(env):
    # cu_a also becomes a Client User of Beta, and foh1 also works at Beta:
    # foh1 is reachable through two clients but is still ONE request.
    env.db.add(
        UserClientAssignment(user_id=env.users["cu_a"].id, client_id=env.beta.id, assignment_type=CLIENT_USER)
    )
    env.db.add(
        EmployeeClientAssignment(
            employee_id=env.emps["foh1"].id,
            client_id=env.beta.id,
            source_key="m-foh1",
            status="CURRENT",
            start_date=date(2024, 6, 1),
        )
    )
    env.db.commit()
    assert env.as_user("cu_a").get(COUNT).json()["pending"] == 3  # foh1, foh2, beta1


@pytest.mark.parametrize("dept", [None, "", "   ", "Dijital Team"])
def test_badge_excludes_back_of_house_and_unknown_department(env, dept):
    env.emps["foh2"].department = dept
    env.db.commit()
    assert env.as_user("cu_a").get(COUNT).json()["pending"] == 1


def test_badge_excludes_synthetic_and_decided_requests(env):
    _new(env, rid="SYN-R9")
    env.requests["foh2"].status = "approved"
    env.db.commit()
    body = env.as_user("cu_a").get(COUNT).json()
    assert body["pending"] == 1 and body["synthetic_pending"] == 1


def test_badge_is_not_cleared_by_reading_notifications(env):
    _sync(env)
    _new(env)
    _sync(env)
    c = env.as_user("cu_a")
    before = c.get(COUNT).json()["pending"]
    assert c.post(READ, json={"all": True}).status_code == 200
    assert c.get(COUNT).json()["pending"] == before == 3


# --------------------------------------------------------------------------- #
# 3. In-app notifications                                                     #
# --------------------------------------------------------------------------- #
def test_first_activation_is_a_read_baseline(env):
    result = _sync(env)
    assert result.status == "baseline_established" and result.baseline > 0 and result.created == 0
    assert all(i.read_at is not None and i.baseline for i in env.db.query(LeaveApprovalInboxItem))
    body = env.as_user("cu_a").get(LIST).json()
    assert body["unread"] == 0
    assert {i["state"] for i in body["items"]} == {"awaiting"}


def test_new_request_notifies_each_authorised_approver_once(env):
    _sync(env)
    r = _new(env)
    result = _sync(env)
    recipients = {
        i.recipient_user_id for i in env.db.query(LeaveApprovalInboxItem).filter_by(leave_request_id=r.id)
    }
    expected = {env.users[k].id for k in ("cu_a", "cm_wide_a", "super")}
    assert recipients == expected and result.created == 3
    # Repeated syncs never duplicate.
    assert _sync(env).created == 0
    assert env.db.query(LeaveApprovalInboxItem).filter_by(leave_request_id=r.id).count() == 3


def test_in_app_works_with_email_flag_off_and_is_gated_by_ui_flag(env):
    env.settings.leave_approval_notifications_enabled = False
    _sync(env)
    r = _new(env)
    assert _sync(env).created == 3
    env.settings.leave_approval_ui_enabled = False
    r2 = _new(env, rid="7102")
    assert _sync(env).created == 0
    assert env.db.query(LeaveApprovalInboxItem).filter_by(leave_request_id=r2.id).count() == 0
    c = env.as_user("cu_a")
    assert c.get(LIST).json() == {"enabled": False, "read_only": False, "preview": False, "unread": 0, "items": []}
    assert c.post(READ, json={"all": True}).status_code == 404
    del r


def test_notification_payload(env):
    _sync(env)
    r = _new(env)
    _sync(env)
    body = env.as_user("cu_a").get(LIST).json()
    assert body["unread"] == 1
    item = next(i for i in body["items"] if i["request_id"] == str(r.id))
    assert item["is_new"] is True and item["is_read"] is False and item["state"] == "awaiting"
    assert item["team_member"] == "Tharindu Test"
    assert item["client_name"] == "Acme Corp"
    assert item["leave_type"] == "Annual"
    assert (item["start_date"], item["end_date"], item["amount"], item["units"]) == (
        "2027-04-05",
        "2027-04-06",
        2.0,
        "days",
    )
    assert item["status"] == "pending_approval"
    assert item["link"] == f"/leave?tab=approvals&request={r.id}"


def test_other_approver_decision_resolves_everyone(env):
    _sync(env)
    r = _new(env)
    env.fake.rows[r.bamboo_request_id] = base.raw(r.bamboo_request_id, env.emps["foh2"].bamboo_employee_id)
    r.request_version = base.parse_time_off_row(env.fake.rows[r.bamboo_request_id]).version
    env.db.commit()
    _sync(env)
    resp = env.as_user("cm_wide_a").post(
        f"/api/v1/leave/approvals/{r.id}/decision",
        json={"decision": "approve", "request_version": r.request_version},
    )
    assert resp.status_code == 200, resp.text
    for user in ("cu_a", "super"):
        (item,) = _items(env, user, r)
        assert item.resolved_at is not None and item.resolution == "approved"
        listed = next(i for i in env.as_user(user).get(LIST).json()["items"] if i["request_id"] == str(r.id))
        assert listed["state"] == "resolved" and listed["is_new"] is False
    assert env.as_user("cu_a").get(LIST).json()["unread"] == 0


@pytest.mark.parametrize(
    ("status", "resolution"), [("approved", "approved"), ("denied", "rejected"), ("canceled", "cancelled")]
)
def test_native_bamboohr_outcome_resolves_on_sync(env, status, resolution):
    _sync(env)
    r = _new(env)
    _sync(env)
    r.status = status
    env.db.commit()
    assert _sync(env).resolved == 3
    assert {i.resolution for i in env.db.query(LeaveApprovalInboxItem).filter_by(leave_request_id=r.id)} == {
        resolution
    }


def test_amended_request_gets_exactly_one_new_notification(env):
    _sync(env)
    r = _new(env)
    _sync(env)
    env.as_user("cu_a").post(READ, json={"request_id": str(r.id)})
    r.request_version = "v2"
    env.db.commit()
    _sync(env)
    items = sorted(_items(env, "cu_a", r), key=lambda i: i.request_version)
    assert [i.request_version for i in items] == ["v1", "v2"]
    assert items[0].resolution == "request_changed" and items[1].read_at is None
    _sync(env)
    assert len(_items(env, "cu_a", r)) == 2
    assert env.as_user("cu_a").get(LIST).json()["unread"] == 1


def test_late_approver_sees_known_request_as_read_not_new(env):
    _sync(env)
    r = _new(env)
    _sync(env)
    env.db.add(
        UserClientAssignment(user_id=env.users["nobody"].id, client_id=env.acme.id, assignment_type=CLIENT_USER)
    )
    env.db.commit()
    _sync(env)
    (item,) = _items(env, "nobody", r)
    assert item.read_at is not None
    assert env.as_user("nobody").get(LIST).json()["unread"] == 0


def test_no_notifications_for_ineligible_or_synthetic_or_unauthorised(env):
    _sync(env)
    boh = _new(env, key="boh", rid="7201")
    syn = _new(env, rid="SYN-7202")
    _sync(env)
    assert (
        env.db.query(LeaveApprovalInboxItem)
        .filter(LeaveApprovalInboxItem.leave_request_id.in_([boh.id, syn.id]))
        .count()
        == 0
    )
    for user in ("portal_admin", "cs_a", "cm_team_a"):
        assert env.as_user(user).get(LIST).json()["unread"] == 0


def test_retrieval_revalidates_current_authority(env):
    _sync(env)
    r = _new(env)
    _sync(env)
    assert env.as_user("cu_a").get(LIST).json()["unread"] == 1
    a = env.db.query(UserClientAssignment).filter_by(user_id=env.users["cu_a"].id).one()
    a.status = "ENDED"
    env.db.commit()
    body = env.as_user("cu_a").get(LIST).json()
    assert body["items"] == [] and body["unread"] == 0
    del r


def test_read_state_is_durable_per_user_and_never_changes_the_request(env):
    _sync(env)
    r = _new(env)
    r2 = _new(env, key="foh1", rid="7102")
    _sync(env)
    c = env.as_user("cu_a")
    assert c.get(LIST).json()["unread"] == 2
    out = c.post(READ, json={"request_id": str(r.id)}).json()
    assert out == {"changed": 1, "unread": 1}
    # Durable: a fresh client (another device) sees the same state.
    assert env.as_user("cu_a").get(LIST).json()["unread"] == 1
    # Per user: cm_wide_a is unaffected.
    assert env.as_user("cm_wide_a").get(LIST).json()["unread"] == 2
    c = env.as_user("cu_a")
    assert c.post(READ, json={"all": True}).json() == {"changed": 1, "unread": 0}
    env.db.refresh(r)
    env.db.refresh(r2)
    assert r.status == r2.status == "requested"
    assert env.fake.posts == []


def test_cannot_mark_someone_elses_notification(env):
    _sync(env)
    r = _new(env)
    _sync(env)
    (theirs,) = _items(env, "cm_wide_a", r)
    assert env.as_user("cu_a").post(READ, json={"ids": [str(theirs.id)]}).json()["changed"] == 0
    env.db.refresh(theirs)
    assert theirs.read_at is None


# --------------------------------------------------------------------------- #
# 4. View-As                                                                  #
# --------------------------------------------------------------------------- #
def test_view_as_shows_target_preview_and_refuses_mutations(env):
    _sync(env)
    r = _new(env)
    _sync(env)
    c = _view_as(env, "super", "cu_a")
    body = c.get(LIST).json()
    assert body["preview"] is True and body["read_only"] is True
    assert body["unread"] == 1 and {i["request_id"] for i in body["items"]} >= {str(r.id)}
    for payload in ({"all": True}, {"request_id": str(r.id)}, {"ids": [str(_items(env, "cu_a", r)[0].id)]}):
        resp = c.post(READ, json=payload)
        assert resp.status_code == 403 and resp.json()["detail"]["error_code"] == "view_as_read_only"
    decision = c.post(
        f"/api/v1/leave/approvals/{r.id}/decision",
        json={"decision": "approve", "request_version": r.request_version},
    )
    assert decision.status_code == 403
    assert all(i.read_at is None for i in _items(env, "cu_a", r))
    assert env.fake.posts == [] and env.sent == []


def test_prospective_view_as_has_no_notifications(env):
    _sync(env)
    _new(env)
    _sync(env)
    c = env.as_user("super")
    env.state.view_as = SimpleNamespace(id="s", target_kind="prospective")
    body = c.get(LIST).json()
    assert body["preview"] is True and body["items"] == [] and body["unread"] == 0


# --------------------------------------------------------------------------- #
# Sync stage integration                                                      #
# --------------------------------------------------------------------------- #
def test_inbox_failure_never_breaks_the_sync_stage(env, monkeypatch):
    from app.services.sync import stages

    monkeypatch.setattr(stages, "get_settings", lambda: env.settings, raising=False)
    from app.core import config

    monkeypatch.setattr(config, "get_settings", lambda: env.settings)

    def boom(*_a, **_k):
        raise RuntimeError("inbox down")

    monkeypatch.setattr(inbox, "sync_leave_approval_inbox", boom)
    out = stages.leave_approval_stage(env.db, actor_user_id=None)
    assert out["status"] == "ok" and out["inbox"] == {"status": "error", "error": "RuntimeError"}


def test_sync_stage_creates_in_app_notifications(env, monkeypatch):
    from app.core import config
    from app.services.sync import stages

    monkeypatch.setattr(config, "get_settings", lambda: env.settings)
    stages.leave_approval_stage(env.db, actor_user_id=None)
    env.db.commit()
    r = _new(env)
    out = stages.leave_approval_stage(env.db, actor_user_id=None)
    env.db.commit()
    assert out["inbox"]["created"] == 3
    assert len(_items(env, "cu_a", r)) == 1


# --------------------------------------------------------------------------- #
# 5. Email                                                                    #
# --------------------------------------------------------------------------- #
def _email_ready(env, *, email="yasiru.perera@example.com", rid="7301"):
    notif.queue_leave_approval_notifications(env.db, env.settings)  # baseline
    env.db.commit()
    env.users["cu_a"].email = email
    env.db.commit()
    r = _new(env, rid=rid)
    notif.queue_leave_approval_notifications(env.db, env.settings)
    env.db.commit()
    return r


def test_email_subject_greeting_body_and_link(env):
    env.settings.portal_public_url = "https://portal-dev.example.com"
    r = _email_ready(env)
    result = notif.process_leave_approval_notifications(env.db, env.settings)
    assert result.sent == 2
    msg = next(m for m in env.sent if m.to == "yasiru.perera@example.com")
    # The DEV environment marker is the existing transport convention; Prod has none.
    assert msg.subject == "[DEV TEST] Customer Portal | New Leave Request Awaiting Approval"
    assert "Dear Yasiru," in msg.text_body and "Dear Yasiru," in msg.html_body
    intro = (
        "A team member assigned to your organisation has submitted a leave request that is awaiting your approval."
    )
    assert intro in msg.text_body
    link = f"https://portal-dev.example.com/leave?tab=approvals&request={r.id}"
    assert f'href="{html.escape(link)}"' in msg.html_body and link in msg.text_body
    assert "Review Leave Request" in msg.html_body
    for label, value in [
        ("Team member", "Tharindu Test"),
        ("Client", "Acme Corp"),
        ("Leave type", "Annual"),
        ("Start date", "05 Apr 2027"),
        ("End date", "06 Apr 2027"),
        ("Duration", "2 days"),
    ]:
        assert f"{label}: {value}" in msg.text_body
    assert "token" not in link


def test_email_generic_mailbox_greets_hello(env):
    _email_ready(env, email="admin@example.com")
    notif.process_leave_approval_notifications(env.db, env.settings)
    msg = next(m for m in env.sent if m.to == "admin@example.com")
    assert msg.text_body.splitlines()[msg.text_body.splitlines().index("Hello,")] == "Hello,"
    assert "Dear" not in msg.text_body


def test_email_html_escapes_untrusted_values_and_omits_notes(env):
    env.emps["foh2"].preferred_name = ""
    env.emps["foh2"].display_name = "<script>alert(1)</script>"
    env.emps["foh2"].first_name = "<script>alert(1)</script>"
    env.db.commit()
    r = _email_ready(env)
    r.employee_note = "medical: secret"  # never rendered, even if such a field were set
    notif.process_leave_approval_notifications(env.db, env.settings)
    msg = env.sent[0]
    assert "<script>" not in msg.html_body and "&lt;script&gt;" in msg.html_body
    assert "medical" not in msg.html_body and "medical" not in msg.text_body


def test_email_recipients_are_customer_approvers_only_and_active(env):
    env.users["cm_wide_a"].is_active = False
    env.db.commit()
    r = _email_ready(env)
    rows = env.db.query(LeaveApprovalNotification).filter_by(leave_request_id=r.id).all()
    assert {n.recipient_user_id for n in rows} == {env.users["cu_a"].id}
    for user in ("super", "portal_admin", "cs_a"):
        assert env.users[user].id not in {n.recipient_user_id for n in rows}


def test_email_dedupes_across_relationships(env):
    # cu_a is ALSO a client-wide Client Manager of Acme: still one email.
    from app.models.assignment import CLIENT_MANAGER, CLIENT_WIDE

    env.db.add(
        UserClientAssignment(
            user_id=env.users["cu_a"].id,
            client_id=env.acme.id,
            assignment_type=CLIENT_MANAGER,
            manager_scope=CLIENT_WIDE,
        )
    )
    env.db.commit()
    r = _email_ready(env)
    assert (
        env.db.query(LeaveApprovalNotification)
        .filter_by(leave_request_id=r.id, recipient_user_id=env.users["cu_a"].id)
        .count()
        == 1
    )


def test_no_email_when_writeback_off_or_request_not_approvable(env):
    env.settings.bamboo_leave_writeback_enabled = False
    assert notif.emails_effective(env.settings) is False
    assert notif.queue_leave_approval_notifications(env.db, env.settings).status == "disabled"
    env.settings.bamboo_leave_writeback_enabled = True
    notif.queue_leave_approval_notifications(env.db, env.settings)  # baseline
    env.db.commit()
    lt = env.db.query(LeaveType).one()
    r = LeaveRequest(
        employee_id=env.emps["foh2"].id,
        leave_type_id=lt.id,
        bamboo_request_id="7999",
        status="requested",
        start_date=date(2027, 5, 1),
        end_date=date(2027, 5, 1),
        amount=1,
        units="days",
        request_version="v1",
    )
    env.db.add(r)
    env.db.commit()
    result = notif.queue_leave_approval_notifications(env.db, env.settings)
    env.db.commit()
    assert result.queued == 0 and result.suppressed == 2
    rows = env.db.query(LeaveApprovalNotification).filter_by(leave_request_id=r.id).all()
    assert {(n.status, n.last_error) for n in rows} == {(NOTIFY_SKIPPED, "approval_not_possible")}
    assert notif.process_leave_approval_notifications(env.db, env.settings).sent == 0
    assert env.sent == []


def test_email_failure_is_recorded_retried_and_never_raises(env, monkeypatch):
    _email_ready(env)

    class Broken:
        def send(self, _m):
            raise RuntimeError("smtp down")

    monkeypatch.setattr(notif, "build_transport", lambda _s: Broken())
    result = notif.process_leave_approval_notifications(env.db, env.settings)
    assert result.failed == 2 and result.sent == 0
    rows = env.db.query(LeaveApprovalNotification).filter(LeaveApprovalNotification.attempts > 0).all()
    assert all(n.status == NOTIFY_PENDING and "smtp down" in n.last_error for n in rows)
    for _ in range(notif.MAX_ATTEMPTS):
        notif.process_leave_approval_notifications(env.db, env.settings)
    assert {n.status for n in rows} == {NOTIFY_FAILED}
    assert EMAIL_STATUS_LABELS[NOTIFY_SENT] == "accepted_by_transport"


def test_stale_sending_row_is_never_resent(env):
    r = _email_ready(env)
    row = env.db.query(LeaveApprovalNotification).filter_by(leave_request_id=r.id, status=NOTIFY_PENDING).first()
    row.status = "sending"
    env.db.commit()
    assert notif.recover_stale_sending(env.db, now=datetime.now(UTC) + timedelta(minutes=16)) == 1
    env.db.refresh(row)
    assert (row.status, row.last_error) == (NOTIFY_FAILED, "send_outcome_unknown")
    notif.process_leave_approval_notifications(env.db, env.settings)
    assert all(m.to != env.db.get(base.User, row.recipient_user_id).email for m in env.sent)


def test_email_revalidates_status_before_send(env):
    r = _email_ready(env)
    r.status = "canceled"
    env.db.commit()
    assert notif.process_leave_approval_notifications(env.db, env.settings).sent == 0
    assert env.sent == []


# --------------------------------------------------------------------------- #
# 6. leave.approve_all is Portal Super Administrator only                     #
# --------------------------------------------------------------------------- #
def test_super_only_permissions_require_the_super_role(env, monkeypatch):
    settings = env.settings.model_copy(update={"entitlements_enabled": True})
    stray = {PERM_LEAVE_APPROVE_ALL, PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW}
    # A stray direct grant row and a role_permissions edge on another role.
    monkeypatch.setattr(perms_svc, "active_permission_keys_for_user", lambda _db, _uid: set(stray))
    monkeypatch.setattr(perms_svc, "permission_keys_for_role_keys", lambda _db, _keys: set(stray))
    for user in ("portal_admin", "cu_a", "nobody"):
        held = perms_svc._compute_permissions_uncached(env.db, env.users[user], settings).permissions
        assert not (held & stray), user
    super_perms = perms_svc._compute_permissions_uncached(env.db, env.users["super"], settings).permissions
    assert stray <= super_perms


def test_revoked_super_role_loses_approve_all(env):
    row = env.db.query(UserRole).filter_by(user_id=env.users["super"].id).one()
    row.revoked_at = datetime.now(UTC)
    env.db.commit()
    held = perms_svc._compute_permissions_uncached(env.db, env.users["super"], env.settings).permissions
    assert PERM_LEAVE_APPROVE_ALL not in held
    assert env.as_user("super").get(COUNT).json()["pending"] == 0


def test_internal_provenance_follows_effective_user_under_view_as(env):
    from app.api.v1.leave import _viewer
    from app.services.scope import compute_scope

    def viewer_for(user):
        u = env.users[user]
        return _viewer(compute_scope(env.db, u), perms_svc._compute_permissions_uncached(env.db, u, env.settings))

    # A Super Administrator viewing as a customer sees the customer's view.
    assert viewer_for("cu_a").internal is False
    assert viewer_for("portal_admin").internal is False
    assert viewer_for("super").internal is True


def test_super_role_cannot_be_granted_by_ordinary_admin(env):
    assert ROLE_PORTAL_SUPER_ADMINISTRATOR
    c = env.as_user("portal_admin")
    resp = c.post(
        f"/api/v1/admin/users/{env.users['nobody'].id}/roles", json={"role_key": ROLE_PORTAL_SUPER_ADMINISTRATOR}
    )
    assert resp.status_code in (400, 403)
    resp = c.post(
        f"/api/v1/admin/users/{env.users['nobody'].id}/permissions",
        json={"permission_key": PERM_LEAVE_APPROVE_ALL},
    )
    assert resp.status_code in (400, 403, 404, 422)


# --------------------------------------------------------------------------- #
# Migration b06c7d8e9fa5                                                      #
# --------------------------------------------------------------------------- #
def _migration():
    import importlib.util
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[3] / "database/migrations/versions/b06c7d8e9fa5_leave_approval_inbox.py"
    )
    spec = importlib.util.spec_from_file_location("mig_b06c7d8e9fa5", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("dialect", ["mssql", "sqlite"])
def test_inbox_migration_renders(dialect):
    import io

    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    module = _migration()
    assert (module.revision, module.down_revision) == ("b06c7d8e9fa5", "af5b6c7d8e94")
    module._has = lambda: False
    buf = io.StringIO()
    ctx = MigrationContext.configure(dialect_name=dialect, opts={"as_sql": True, "output_buffer": buf})
    with Operations.context(ctx):
        module.upgrade()
    ddl = buf.getvalue()
    assert "CREATE TABLE leave_approval_inbox" in ddl and "uq_leave_inbox_req_rcpt_ver" in ddl


def test_inbox_migration_is_idempotent_and_downgrade_refuses_with_rows():
    import sqlalchemy as sa
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE leave_requests (id CHAR(32) PRIMARY KEY)"))
        conn.execute(sa.text("CREATE TABLE users (id CHAR(32) PRIMARY KEY)"))
        module = _migration()
        with Operations.context(MigrationContext.configure(conn)):
            module.upgrade()
            module.upgrade()  # idempotent
            conn.execute(
                sa.text(
                    "INSERT INTO leave_approval_inbox (id, created_at, updated_at, leave_request_id, "
                    "recipient_user_id, request_version) VALUES ('a', '2026-12-11', '2026-12-11', 'r', 'u', 'v1')"
                )
            )
            with pytest.raises(RuntimeError, match="Refusing to downgrade"):
                module.downgrade()
            conn.execute(sa.text("DELETE FROM leave_approval_inbox"))
            module.downgrade()
        assert not sa.inspect(conn).has_table("leave_approval_inbox")


# v2.31.2: the remembered unroutable keys must always fit
# portal_runtime_config.value (Unicode(4000)); Azure SQL enforces the length.
def test_unroutable_memory_fits_runtime_config_column(env):
    from app.models.runtime_config import PortalRuntimeConfig

    lt = env.db.query(LeaveType).one()
    requests = [
        LeaveRequest(
            employee_id=env.emps["foh2"].id,
            leave_type_id=lt.id,
            bamboo_request_id=str(9000 + i),
            status="requested",
            start_date=date(2027, 5, 1),
            end_date=date(2027, 5, 2),
            amount=1,
            units="days",
            request_version="f" * 64,
        )
        for i in range(400)
    ]
    env.db.add_all(requests)
    env.db.flush()
    notif._remember_unroutable(env.db, env.settings, requests[:300])
    notif._remember_unroutable(env.db, env.settings, requests[300:])
    row = env.db.get(PortalRuntimeConfig, (notif.CONFIG_UNROUTABLE_REPORTED, env.settings.environment))
    limit = PortalRuntimeConfig.__table__.c.value.type.length
    assert len(row.value) <= limit
    # The newest requests are remembered (not re-reported); repeats add nothing.
    assert notif._new_unroutable(env.db, env.settings, requests[-50:]) == []
    before = row.value
    notif._remember_unroutable(env.db, env.settings, requests[-50:])
    assert row.value == before


# v2.31.4: Production's env MAIL_ALLOWLIST is enabled and empty; a leave email
# to a revalidated approver must pass it there, while DEV/UAT stay restricted.
@pytest.mark.parametrize("environment, allowed", [("prod", True), ("uat", False), ("dev", False)])
def test_leave_email_policy_approval_only_in_production(env, environment, allowed):
    from app.services.mail import transport as mail_transport

    settings = env.settings.model_copy(update={
        "environment": environment, "mail_allowlist": "", "mail_allowlist_disabled": False})
    msg = notif.render_email(env.db, settings, env.requests["foh1"], env.users["cu_a"])
    assert msg.policy_approved is allowed
    if allowed:
        mail_transport._guard_allowlist(msg, settings)
    else:
        with pytest.raises(mail_transport.NotAllowlistedError):
            mail_transport._guard_allowlist(msg, settings)
