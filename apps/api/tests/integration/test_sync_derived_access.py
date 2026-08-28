"""
Full-sync derived-access reconciliation stage (runs last in the
orchestrator). Fixture-based, no live BambooHR.
"""
from datetime import date

from app.models.derived_access import GRANT_ACTIVE, GRANT_REVOKED, DerivedAccessGrant
from app.models.user import User
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, SyncInput, run_full_sync


def _input(*, manager_email_1001="bp@dijitalteam.example", cm_email="cm@dijitalteam.example") -> SyncInput:
    return SyncInput(
        client_rows=[{"name": "Acme Corp", "source_key": "acme-corp"}],
        employee_rows=[
            {
                "bamboo_employee_id": "1001", "employee_number": "EN1001",
                "first_name": "Nadia", "last_name": "Silva", "display_name": "Nadia Silva",
                "status": "Active", "manager_email": manager_email_1001,
            },
        ],
        assignment_rows=[
            {
                "employee_bamboo_id": "1001", "client_source_key": "acme-corp",
                "source_key": "clientdetail:1001:acme-corp", "start_date": date(2024, 1, 15),
                "client_manager_name": "A Manager", "client_manager_email": cm_email,
                "client_manager_phone": "",
            },
        ],
        as_of=date(2026, 8, 18),
        derived_access_reconcile_enabled=True,
    )


def _seed_users(db):
    db.add_all(
        [
            User(
                entra_object_id="bp-oid", email="bp@dijitalteam.example",
                email_normalized="bp@dijitalteam.example",
            ),
            User(
                entra_object_id="cm-oid", email="cm@dijitalteam.example",
                email_normalized="cm@dijitalteam.example",
            ),
        ]
    )
    db.commit()


def test_full_sync_creates_bp_and_cm_derived_grants(db_session):
    _seed_users(db_session)
    result = run_full_sync(db_session, _input(), mode=MODE_LIVE)

    assert result.status == "SUCCESS"
    step = result.step_results["derived_access"]
    assert step["status"] == "applied"
    assert step["created"] == 2  # one BP + one CM

    kinds = sorted(g.kind for g in db_session.query(DerivedAccessGrant).filter_by(status=GRANT_ACTIVE))
    assert kinds == ["BUSINESS_PARTNER", "CLIENT_MANAGER"]
    cm = db_session.query(DerivedAccessGrant).filter_by(kind="CLIENT_MANAGER").one()
    assert cm.manager_scope == "TEAM_SCOPED"  # never client-wide from a sync


def test_full_sync_derived_reconcile_is_idempotent(db_session):
    _seed_users(db_session)
    run_full_sync(db_session, _input(), mode=MODE_LIVE)
    first = {(g.source_key, g.status) for g in db_session.query(DerivedAccessGrant).all()}

    r2 = run_full_sync(db_session, _input(), mode=MODE_LIVE)
    assert r2.step_results["derived_access"]["created"] == 0
    assert {(g.source_key, g.status) for g in db_session.query(DerivedAccessGrant).all()} == first


def test_dry_run_reports_proposed_derived_grants_but_writes_nothing(db_session):
    _seed_users(db_session)
    result = run_full_sync(db_session, _input(), mode=MODE_DRY_RUN)

    step = result.step_results["derived_access"]
    assert step["status"] == "dry_run"
    assert step["created"] == 2
    assert db_session.query(DerivedAccessGrant).count() == 0  # rolled back with the rest of the dry run


def test_reports_to_change_revokes_the_old_bp_and_derives_the_new_one(db_session):
    _seed_users(db_session)
    db_session.add(
        User(
            entra_object_id="bp2-oid", email="bp2@dijitalteam.example",
            email_normalized="bp2@dijitalteam.example",
        )
    )
    db_session.commit()

    run_full_sync(db_session, _input(), mode=MODE_LIVE)
    old_bp = db_session.query(User).filter_by(entra_object_id="bp-oid").one()
    assert (
        db_session.query(DerivedAccessGrant)
        .filter_by(user_id=old_bp.id, kind="BUSINESS_PARTNER", status=GRANT_ACTIVE)
        .count()
        == 1
    )

    # the employee's Reports-To now points at a different person
    run_full_sync(db_session, _input(manager_email_1001="bp2@dijitalteam.example"), mode=MODE_LIVE)

    old_row = db_session.query(DerivedAccessGrant).filter_by(user_id=old_bp.id, kind="BUSINESS_PARTNER").one()
    assert old_row.status == GRANT_REVOKED  # soft-closed, not deleted
    assert old_row.revoked_at is not None

    new_bp = db_session.query(User).filter_by(entra_object_id="bp2-oid").one()
    assert (
        db_session.query(DerivedAccessGrant)
        .filter_by(user_id=new_bp.id, kind="BUSINESS_PARTNER", status=GRANT_ACTIVE)
        .count()
        == 1
    )
    # the CM grant (unchanged relationship) is untouched
    assert db_session.query(DerivedAccessGrant).filter_by(kind="CLIENT_MANAGER", status=GRANT_ACTIVE).count() == 1
