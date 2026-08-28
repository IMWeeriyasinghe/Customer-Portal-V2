"""
Orphan diagnostics, malformed-source-identity handling, and
future-starter Business Partner visibility policy.
"""
import uuid
from datetime import UTC, date, datetime

from app.core.config import Settings
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.derived_access import (
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    KIND_CLIENT_MANAGER,
    SOURCE_CLIENT_DETAILS,
    SOURCE_REPORTS_TO,
    DerivedAccessGrant,
    DerivedAccessSuppression,
)
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.user import User
from app.services.derived_access import find_orphaned_derived_access, reconcile_all, reconcile_user
from app.services.scope import compute_scope

NOW = datetime(2026, 8, 28, tzinfo=UTC)
READ_ON = Settings(environment="test", database_url="sqlite:///:memory:", derived_access_read_enabled=True)


def _u(db, email):
    u = User(entra_object_id="oid-" + uuid.uuid4().hex[:10], email=email, email_normalized=email.lower())
    db.add(u)
    db.flush()
    return u


# --------------------------------------------------------------------------
# Orphan diagnostics
# --------------------------------------------------------------------------


def test_orphan_diagnostics_flag_dangling_grants_and_suppressions(db_session):
    u = _u(db_session, "mgr@x.com")
    db_session.add_all([
        DerivedAccessGrant(
            user_id=u.id, entra_object_id="x", kind=KIND_BUSINESS_PARTNER, employee_id=uuid.uuid4(),
            status=GRANT_ACTIVE, source=SOURCE_REPORTS_TO, source_key="derived:bp:orphan:1",
            first_derived_at=NOW, last_verified_at=NOW,
        ),
        DerivedAccessGrant(
            user_id=u.id, entra_object_id="x", kind=KIND_CLIENT_MANAGER, client_id=uuid.uuid4(),
            manager_scope="TEAM_SCOPED", status=GRANT_ACTIVE, source=SOURCE_CLIENT_DETAILS,
            source_key="derived:cm:orphan:1", first_derived_at=NOW, last_verified_at=NOW,
        ),
        DerivedAccessSuppression(
            suppression_key="derived:bp:nobody:99", kind="BUSINESS_PARTNER", is_active=True,
            reason="stale", suppressed_by_user_id=u.id, suppressed_at=NOW,
        ),
    ])
    db_session.commit()

    diag = find_orphaned_derived_access(db_session)
    assert diag["bp_grant_employee_missing"]["count"] == 1
    assert diag["cm_grant_client_missing"]["count"] == 1
    assert diag["suppression_without_grant"]["count"] == 1
    assert "derived:bp:orphan:1" in diag["bp_grant_employee_missing"]["sample"]


def test_orphan_cm_grant_with_no_current_junction_is_flagged(db_session):
    u = _u(db_session, "cm@x.com")
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()
    # a CM grant whose client exists but the manager has no current junction
    db_session.add(
        DerivedAccessGrant(
            user_id=u.id, entra_object_id=u.entra_object_id, kind=KIND_CLIENT_MANAGER,
            client_id=client.id, manager_scope="TEAM_SCOPED", status=GRANT_ACTIVE,
            source=SOURCE_CLIENT_DETAILS, source_key=f"derived:cm:{u.id}:{client.id}",
            first_derived_at=NOW, last_verified_at=NOW,
        )
    )
    db_session.commit()

    diag = find_orphaned_derived_access(db_session)
    assert diag["cm_grant_no_current_junction"]["count"] == 1


def test_orphaned_grants_never_provide_effective_access(db_session):
    u = _u(db_session, "mgr@x.com")
    db_session.add(
        DerivedAccessGrant(
            user_id=u.id, entra_object_id=u.entra_object_id, kind=KIND_BUSINESS_PARTNER,
            employee_id=uuid.uuid4(), status=GRANT_ACTIVE, source=SOURCE_REPORTS_TO,
            source_key=f"derived:bp:{u.id}:ghost", first_derived_at=NOW, last_verified_at=NOW,
        )
    )
    db_session.commit()
    scope = compute_scope(db_session, u, settings=READ_ON)
    # the id is in the set but resolves to no active employee -> 404 downstream
    from app.repositories.employees import get_visible_employee

    ghost_id = next(iter(scope.visible_employee_ids))
    assert get_visible_employee(db_session, scope, ghost_id) is None


# --------------------------------------------------------------------------
# Malformed / compound source identities in the full pass
# --------------------------------------------------------------------------


def test_full_reconcile_skips_and_counts_malformed_client_manager_emails(db_session):
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()
    emp = Employee(bamboo_employee_id="1", display_name="S", first_name="S", last_name="S", status="Active")
    db_session.add(emp)
    db_session.flush()
    eca = EmployeeClientAssignment(employee_id=emp.id, client_id=client.id, source_key="k", status="CURRENT")
    db_session.add(eca)
    db_session.flush()
    # a legacy compound row that upstream parsing would now split, but is
    # still present here
    cm = ClientManager(
        client_id=client.id, manager_name="", manager_email="a@x.com | b@x.com",
        manager_email_normalized="a@x.com | b@x.com", source_key="legacy:compound",
        is_active=True, first_seen_at=NOW, last_seen_at=NOW, last_synced_at=NOW,
    )
    db_session.add(cm)
    db_session.flush()
    db_session.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca.id, client_manager_id=cm.id,
            source_key=f"{eca.id}:{cm.id}", is_current=True, first_seen_at=NOW, last_seen_at=NOW,
        )
    )
    db_session.commit()

    step = reconcile_all(db_session, dry_run=True, now=NOW).as_step_result(dry_run=True)
    assert "a@x.com | b@x.com" in step["malformed_source_identities_skipped"]
    assert step["created"] == 0  # never split-and-guessed into two grants


# --------------------------------------------------------------------------
# Future-starter Business Partner policy (remediation §5)
# --------------------------------------------------------------------------


def test_business_partner_may_see_a_future_starter_report(db_session):
    mgr = _u(db_session, "mgr@x.com")
    fs = Employee(
        bamboo_employee_id="fs1", display_name="Future Starter", first_name="F", last_name="S",
        manager_email="mgr@x.com", status="Unknown", employment_lifecycle_state="FUTURE_STARTER",
    )
    db_session.add(fs)
    db_session.commit()

    reconcile_user(db_session, mgr, now=NOW)
    db_session.commit()

    grants = db_session.query(DerivedAccessGrant).filter_by(user_id=mgr.id, status=GRANT_ACTIVE).all()
    assert [g.employee_id for g in grants] == [fs.id]
    scope = compute_scope(db_session, mgr, settings=READ_ON)
    assert fs.id in scope.visible_employee_ids


def test_future_starter_never_creates_client_manager_visibility_without_a_current_assignment(db_session):
    mgr = _u(db_session, "cm@x.com")
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()
    fs = Employee(
        bamboo_employee_id="fs2", display_name="FS", first_name="F", last_name="S",
        status="Unknown", employment_lifecycle_state="FUTURE_STARTER",
    )
    db_session.add(fs)
    db_session.flush()
    # a CLOSED / non-current assignment for the future starter + a manager row
    eca = EmployeeClientAssignment(
        employee_id=fs.id, client_id=client.id, source_key="k", status="CLOSED",
        start_date=date(2027, 1, 1),
    )
    db_session.add(eca)
    db_session.flush()
    cm = ClientManager(
        client_id=client.id, manager_name="M", manager_email="cm@x.com",
        manager_email_normalized="cm@x.com", source_key="cd:acme:cm", is_active=True,
        first_seen_at=NOW, last_seen_at=NOW, last_synced_at=NOW,
    )
    db_session.add(cm)
    db_session.flush()
    db_session.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca.id, client_manager_id=cm.id,
            source_key=f"{eca.id}:{cm.id}", is_current=True, first_seen_at=NOW, last_seen_at=NOW,
        )
    )
    db_session.commit()

    reconcile_user(db_session, mgr, now=NOW)
    db_session.commit()
    # no CURRENT assignment -> no CM grant at all
    assert db_session.query(DerivedAccessGrant).filter_by(kind=KIND_CLIENT_MANAGER).count() == 0
