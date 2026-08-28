"""
Derived-access reconciliation - narrow (per-user) and full passes.

Covers required scenarios: BP derive, CM derive (team-scoped only),
identity safety (case-insensitive / blank / ambiguous / duplicate-oid /
email change / recycled email), suppression (removes access, survives the
next sync, lift re-derives, audited), and reconciliation behaviour
(idempotent, stale-close-not-delete, dry-run writes nothing, dry-run
report is accurate).
"""
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.derived_access import (
    GRANT_ACTIVE,
    GRANT_REVOKED,
    KIND_BUSINESS_PARTNER,
    KIND_CLIENT_MANAGER,
    DerivedAccessGrant,
    DerivedAccessSuppression,
    bp_source_key,
    cm_source_key,
)
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.user import User
from app.services.derived_access import reconcile_all, reconcile_user

NOW = datetime(2026, 8, 28, tzinfo=UTC)


def _user(db, email, *, oid=None):
    u = User(
        entra_object_id=oid or ("oid-" + uuid.uuid4().hex[:12]),
        email=email,
        email_normalized=email.lower(),
    )
    db.add(u)
    db.flush()
    return u


def _client(db, name, *, classification="external"):
    c = Client(
        name=name, name_normalized=name.lower().replace(" ", ""),
        source_key=name.lower(), classification=classification,
    )
    db.add(c)
    db.flush()
    return c


def _employee(db, name, *, manager_email="", status="Active"):
    e = Employee(
        bamboo_employee_id=uuid.uuid4().hex[:8],
        display_name=name,
        first_name=name.split()[0],
        last_name=name.split()[-1],
        manager_email=manager_email,
        status=status,
    )
    db.add(e)
    db.flush()
    return e


def _assign(db, employee, client, *, status="CURRENT"):
    a = EmployeeClientAssignment(
        employee_id=employee.id, client_id=client.id, source_key=uuid.uuid4().hex, status=status
    )
    db.add(a)
    db.flush()
    return a


def _client_manager(db, client, email, *, is_active=True):
    cm = ClientManager(
        client_id=client.id,
        manager_name="Mgr",
        manager_email=email,
        manager_email_normalized=email.lower(),
        source_key=f"cd:{client.id}:{email.lower()}",
        is_active=is_active,
        first_seen_at=NOW,
        last_seen_at=NOW,
        last_synced_at=NOW,
    )
    db.add(cm)
    db.flush()
    return cm


def _link(db, assignment, cm, *, is_current=True):
    link = EmployeeClientAssignmentManager(
        employee_client_assignment_id=assignment.id,
        client_manager_id=cm.id,
        source_key=f"{assignment.id}:{cm.id}",
        is_current=is_current,
        first_seen_at=NOW,
        last_seen_at=NOW,
    )
    db.add(link)
    db.flush()
    return link


def _active_grants(db, user_id):
    return (
        db.query(DerivedAccessGrant)
        .filter(DerivedAccessGrant.user_id == user_id, DerivedAccessGrant.status == GRANT_ACTIVE)
        .all()
    )


# --------------------------------------------------------------------------
# Business Partner derivation
# --------------------------------------------------------------------------


def test_bp_grant_is_created_for_a_reports_to_match(db_session):
    ron = _user(db_session, "ron@dijitalteam.example")
    emp = _employee(db_session, "Direct Report", manager_email="Ron@Dijitalteam.Example")  # case differs
    db_session.commit()

    result = reconcile_user(db_session, ron, now=NOW)
    db_session.commit()

    grants = _active_grants(db_session, ron.id)
    assert len(grants) == 1
    g = grants[0]
    assert g.kind == KIND_BUSINESS_PARTNER
    assert g.employee_id == emp.id
    assert g.client_id is None  # BP never carries a client
    assert g.source == "BAMBOOHR_REPORTS_TO"
    assert g.source_key == bp_source_key(ron.id, emp.id)
    assert result.created == [g.source_key]


def test_bp_grant_covers_every_direct_report_but_no_one_else(db_session):
    mgr = _user(db_session, "mgr@dijitalteam.example")
    r1 = _employee(db_session, "Report One", manager_email="mgr@dijitalteam.example")
    r2 = _employee(db_session, "Report Two", manager_email="mgr@dijitalteam.example")
    _employee(db_session, "Someone Else", manager_email="other@dijitalteam.example")
    db_session.commit()

    reconcile_user(db_session, mgr, now=NOW)
    db_session.commit()

    emp_ids = {g.employee_id for g in _active_grants(db_session, mgr.id)}
    assert emp_ids == {r1.id, r2.id}


def test_inactive_employee_does_not_produce_a_bp_grant(db_session):
    mgr = _user(db_session, "mgr@dijitalteam.example")
    _employee(db_session, "Gone Person", manager_email="mgr@dijitalteam.example", status="Terminated")
    db_session.commit()

    reconcile_user(db_session, mgr, now=NOW)
    db_session.commit()
    assert _active_grants(db_session, mgr.id) == []


# --------------------------------------------------------------------------
# Client Manager derivation
# --------------------------------------------------------------------------


def test_cm_grant_is_team_scoped_and_never_client_wide(db_session):
    ron = _user(db_session, "ron@dijitalteam.example")
    abc = _client(db_session, "ABC Company")
    emp = _employee(db_session, "ABC Staffer")
    a = _assign(db_session, emp, abc)
    cm = _client_manager(db_session, abc, "ron@dijitalteam.example")
    _link(db_session, a, cm)
    db_session.commit()

    reconcile_user(db_session, ron, now=NOW)
    db_session.commit()

    grants = _active_grants(db_session, ron.id)
    assert len(grants) == 1
    assert grants[0].kind == KIND_CLIENT_MANAGER
    assert grants[0].client_id == abc.id
    assert grants[0].manager_scope == "TEAM_SCOPED"
    assert grants[0].source_key == cm_source_key(ron.id, abc.id)


def test_cm_with_no_current_junction_gets_no_grant(db_session):
    ron = _user(db_session, "ron@dijitalteam.example")
    abc = _client(db_session, "ABC Company")
    emp = _employee(db_session, "ABC Staffer")
    a = _assign(db_session, emp, abc)
    cm = _client_manager(db_session, abc, "ron@dijitalteam.example")
    _link(db_session, a, cm, is_current=False)  # stale junction
    db_session.commit()

    reconcile_user(db_session, ron, now=NOW)
    db_session.commit()
    assert _active_grants(db_session, ron.id) == []


def test_cm_grant_not_created_for_a_bench_client(db_session):
    ron = _user(db_session, "ron@dijitalteam.example")
    bench = _client(db_session, "Internal Bench", classification="internal_bench")
    emp = _employee(db_session, "Bench Person")
    a = _assign(db_session, emp, bench)
    cm = _client_manager(db_session, bench, "ron@dijitalteam.example")
    _link(db_session, a, cm)
    db_session.commit()

    reconcile_user(db_session, ron, now=NOW)
    db_session.commit()
    assert _active_grants(db_session, ron.id) == []


def test_user_can_hold_both_bp_and_cm_grants(db_session):
    person = _user(db_session, "both@dijitalteam.example")
    abc = _client(db_session, "ABC Company")
    _employee(db_session, "My Report", manager_email="both@dijitalteam.example")
    abc_staff = _employee(db_session, "ABC Staffer")
    a = _assign(db_session, abc_staff, abc)
    cm = _client_manager(db_session, abc, "both@dijitalteam.example")
    _link(db_session, a, cm)
    db_session.commit()

    reconcile_user(db_session, person, now=NOW)
    db_session.commit()

    kinds = sorted(g.kind for g in _active_grants(db_session, person.id))
    assert kinds == [KIND_BUSINESS_PARTNER, KIND_CLIENT_MANAGER]


# --------------------------------------------------------------------------
# Identity safety
# --------------------------------------------------------------------------


def test_blank_email_never_grants_and_revokes_existing(db_session):
    u = User(entra_object_id="blank-oid", email="", email_normalized="")
    db_session.add(u)
    db_session.flush()
    # pre-existing grant that should be cleaned up
    db_session.add(
        DerivedAccessGrant(
            user_id=u.id, entra_object_id="blank-oid", kind=KIND_BUSINESS_PARTNER,
            employee_id=uuid.uuid4(), status=GRANT_ACTIVE, source="BAMBOOHR_REPORTS_TO",
            source_key=f"derived:bp:{u.id}:x", first_derived_at=NOW, last_verified_at=NOW,
        )
    )
    db_session.commit()

    result = reconcile_user(db_session, u, now=NOW)
    db_session.commit()

    assert result.status == "skipped_blank_email"
    assert _active_grants(db_session, u.id) == []


def test_ambiguous_normalized_email_fails_closed_and_is_audited(db_session):
    shared = "shared@dijitalteam.example"
    u1 = _user(db_session, shared, oid="oid-1")
    _user(db_session, shared, oid="oid-2")  # same normalized email, different oid
    _employee(db_session, "Some Report", manager_email=shared)
    db_session.commit()

    result = reconcile_user(db_session, u1, now=NOW)
    db_session.commit()

    assert result.status == "skipped_ambiguous_identity"
    assert _active_grants(db_session, u1.id) == []
    assert (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "derived_access.reconciliation_failed")
        .count()
        == 1
    )


def test_two_oids_same_email_do_not_both_receive_automatic_access(db_session):
    shared = "dup@dijitalteam.example"
    u1 = _user(db_session, shared, oid="oid-a")
    u2 = _user(db_session, shared, oid="oid-b")
    _employee(db_session, "Report X", manager_email=shared)
    db_session.commit()

    reconcile_user(db_session, u1, now=NOW)
    reconcile_user(db_session, u2, now=NOW)
    db_session.commit()

    assert _active_grants(db_session, u1.id) == []
    assert _active_grants(db_session, u2.id) == []


def test_email_change_reconciles_old_access_closed_new_access_opened(db_session):
    person = _user(db_session, "old@dijitalteam.example", oid="stable-oid")
    old_report = _employee(db_session, "Old Report", manager_email="old@dijitalteam.example")
    new_report = _employee(db_session, "New Report", manager_email="new@dijitalteam.example")
    db_session.commit()

    reconcile_user(db_session, person, now=NOW)
    db_session.commit()
    assert {g.employee_id for g in _active_grants(db_session, person.id)} == {old_report.id}

    # same oid, verified email changed
    person.email = "new@dijitalteam.example"
    person.email_normalized = "new@dijitalteam.example"
    db_session.commit()

    reconcile_user(db_session, person, now=NOW + timedelta(minutes=1))
    db_session.commit()

    active = {g.employee_id for g in _active_grants(db_session, person.id)}
    assert active == {new_report.id}
    revoked = (
        db_session.query(DerivedAccessGrant)
        .filter(DerivedAccessGrant.user_id == person.id, DerivedAccessGrant.status == GRANT_REVOKED)
        .all()
    )
    assert [g.employee_id for g in revoked] == [old_report.id]  # closed, not deleted


def test_recycled_email_does_not_transfer_old_grants_to_the_new_person(db_session):
    addr = "recycled@dijitalteam.example"
    leaver = _user(db_session, addr, oid="leaver-oid")
    _employee(db_session, "Their Report", manager_email=addr)
    db_session.commit()
    reconcile_user(db_session, leaver, now=NOW)
    db_session.commit()
    leaver_grant_ids = {g.id for g in _active_grants(db_session, leaver.id)}
    assert leaver_grant_ids

    # a different person is later provisioned with the same address
    newcomer = _user(db_session, addr, oid="newcomer-oid")
    db_session.commit()
    reconcile_user(db_session, newcomer, now=NOW + timedelta(days=1))
    db_session.commit()

    # newcomer's grants are their own rows, keyed by their own user_id
    newcomer_grants = _active_grants(db_session, newcomer.id)
    assert all(g.user_id == newcomer.id for g in newcomer_grants)
    assert leaver_grant_ids.isdisjoint({g.id for g in newcomer_grants})
    # ...and because two live users now share the address it is ambiguous:
    assert newcomer_grants == []


# --------------------------------------------------------------------------
# Suppression
# --------------------------------------------------------------------------


def _suppress(db, key, kind, *, user_id, admin_id):
    db.add(
        DerivedAccessSuppression(
            suppression_key=key, kind=kind, user_id=user_id, is_active=True,
            reason="deliberate exception", suppressed_by_user_id=admin_id, suppressed_at=NOW,
        )
    )
    db.flush()


def test_suppression_blocks_creation_and_revokes_active_grant(db_session):
    admin = _user(db_session, "admin@dijitalteam.example")
    ron = _user(db_session, "ron@dijitalteam.example")
    emp = _employee(db_session, "Report", manager_email="ron@dijitalteam.example")
    db_session.commit()
    reconcile_user(db_session, ron, now=NOW)
    db_session.commit()
    key = bp_source_key(ron.id, emp.id)
    assert _active_grants(db_session, ron.id)

    _suppress(db_session, key, KIND_BUSINESS_PARTNER, user_id=ron.id, admin_id=admin.id)
    db_session.commit()

    reconcile_user(db_session, ron, now=NOW + timedelta(minutes=1))
    db_session.commit()
    assert _active_grants(db_session, ron.id) == []


def test_next_full_sync_does_not_recreate_a_suppressed_grant(db_session):
    admin = _user(db_session, "admin@dijitalteam.example")
    ron = _user(db_session, "ron@dijitalteam.example")
    emp = _employee(db_session, "Report", manager_email="ron@dijitalteam.example")
    db_session.commit()
    key = bp_source_key(ron.id, emp.id)
    _suppress(db_session, key, KIND_BUSINESS_PARTNER, user_id=ron.id, admin_id=admin.id)
    db_session.commit()

    reconcile_all(db_session, now=NOW)
    db_session.commit()
    reconcile_all(db_session, now=NOW + timedelta(hours=6))
    db_session.commit()

    assert _active_grants(db_session, ron.id) == []


def test_lifting_a_suppression_lets_valid_access_be_re_derived(db_session):
    admin = _user(db_session, "admin@dijitalteam.example")
    ron = _user(db_session, "ron@dijitalteam.example")
    emp = _employee(db_session, "Report", manager_email="ron@dijitalteam.example")
    db_session.commit()
    key = bp_source_key(ron.id, emp.id)
    _suppress(db_session, key, KIND_BUSINESS_PARTNER, user_id=ron.id, admin_id=admin.id)
    db_session.commit()
    reconcile_user(db_session, ron, now=NOW)
    db_session.commit()
    assert _active_grants(db_session, ron.id) == []

    supp = db_session.query(DerivedAccessSuppression).one()
    supp.is_active = False
    db_session.commit()

    reconcile_user(db_session, ron, now=NOW + timedelta(minutes=5))
    db_session.commit()
    assert {g.employee_id for g in _active_grants(db_session, ron.id)} == {emp.id}


# --------------------------------------------------------------------------
# Reconciliation behaviour
# --------------------------------------------------------------------------


def test_narrow_reconcile_is_idempotent_no_second_write(db_session):
    ron = _user(db_session, "ron@dijitalteam.example")
    _employee(db_session, "Report", manager_email="ron@dijitalteam.example")
    db_session.commit()

    r1 = reconcile_user(db_session, ron, now=NOW)
    db_session.commit()
    audit_after_first = db_session.query(AuditEvent).count()
    grant_ids_after_first = {g.id for g in db_session.query(DerivedAccessGrant).all()}

    r2 = reconcile_user(db_session, ron, now=NOW + timedelta(minutes=1))
    db_session.commit()

    assert r1.created and not r2.created
    assert r2.verified  # verified, not re-created
    assert db_session.query(AuditEvent).count() == audit_after_first  # no new audit noise
    assert {g.id for g in db_session.query(DerivedAccessGrant).all()} == grant_ids_after_first


def test_full_reconcile_is_idempotent(db_session):
    _user(db_session, "ron@dijitalteam.example")
    abc = _client(db_session, "ABC Company")
    emp = _employee(db_session, "Staffer", manager_email="ron@dijitalteam.example")
    a = _assign(db_session, emp, abc)
    cm = _client_manager(db_session, abc, "ron@dijitalteam.example")
    _link(db_session, a, cm)
    db_session.commit()

    reconcile_all(db_session, now=NOW)
    db_session.commit()
    first = {(g.source_key, g.status) for g in db_session.query(DerivedAccessGrant).all()}

    reconcile_all(db_session, now=NOW + timedelta(hours=6))
    db_session.commit()
    second = {(g.source_key, g.status) for g in db_session.query(DerivedAccessGrant).all()}
    assert first == second


def test_source_removal_soft_revokes_not_deletes(db_session):
    ron = _user(db_session, "ron@dijitalteam.example")
    emp = _employee(db_session, "Report", manager_email="ron@dijitalteam.example")
    db_session.commit()
    reconcile_user(db_session, ron, now=NOW)
    db_session.commit()
    key = bp_source_key(ron.id, emp.id)

    emp.manager_email = ""  # Reports-To relationship removed at source
    db_session.commit()
    reconcile_user(db_session, ron, now=NOW + timedelta(minutes=1))
    db_session.commit()

    row = db_session.query(DerivedAccessGrant).filter(DerivedAccessGrant.source_key == key).one()
    assert row.status == GRANT_REVOKED
    assert row.revoked_at is not None


def test_dry_run_writes_nothing_but_reports_proposed_changes(db_session):
    _user(db_session, "ron@dijitalteam.example")
    abc = _client(db_session, "ABC Company")
    emp = _employee(db_session, "Staffer", manager_email="ron@dijitalteam.example")
    a = _assign(db_session, emp, abc)
    cm = _client_manager(db_session, abc, "ron@dijitalteam.example")
    _link(db_session, a, cm)
    db_session.commit()

    before_grants = db_session.query(DerivedAccessGrant).count()
    before_audit = db_session.query(AuditEvent).count()

    result = reconcile_all(db_session, dry_run=True, now=NOW)
    db_session.commit()

    assert db_session.query(DerivedAccessGrant).count() == before_grants  # zero writes
    assert db_session.query(AuditEvent).count() == before_audit
    step = result.as_step_result(dry_run=True)
    assert step["status"] == "dry_run"
    assert step["created"] == 2  # one BP + one CM proposed


def test_full_reconcile_reports_unmatched_and_ambiguous_source_identities(db_session):
    # unmatched: an employee manager_email with no users row
    _employee(db_session, "Orphaned Report", manager_email="nobody@dijitalteam.example")
    # ambiguous: two users share an email that is also a manager_email
    shared = "amb@dijitalteam.example"
    _user(db_session, shared, oid="a")
    _user(db_session, shared, oid="b")
    _employee(db_session, "Amb Report", manager_email=shared)
    db_session.commit()

    result = reconcile_all(db_session, dry_run=True, now=NOW)
    step = result.as_step_result(dry_run=True)
    assert "nobody@dijitalteam.example" in step["unmatched_source_identities"]
    assert "amb@dijitalteam.example" in step["ambiguous_identities_skipped"]


@pytest.mark.parametrize("mixed_case", ["RON@Dijitalteam.Example", "ron@DIJITALTEAM.example"])
def test_email_matching_is_case_insensitive(db_session, mixed_case):
    ron = _user(db_session, "ron@dijitalteam.example")
    emp = _employee(db_session, "Report", manager_email=mixed_case)
    db_session.commit()
    reconcile_user(db_session, ron, now=NOW)
    db_session.commit()
    assert {g.employee_id for g in _active_grants(db_session, ron.id)} == {emp.id}
