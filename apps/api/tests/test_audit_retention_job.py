"""
Audit retention archive+verify+purge job (Phase 7 completion, no cloud
resource - LocalFileArchiveAdapter).

Proves: dry-run touches nothing; a live run is refused unless enabled +
cold_enabled + adapter configured; only rows past hot+cold are eligible; an
active legal hold (by any scope) exempts a row from purge forever; a purge is
refused unless the archive step verifies (row count + checksum); the job is
idempotent; every run is audited.
"""
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import Settings
from app.models import User
from app.models.audit import AuditEvent
from app.models.audit_hold import HOLD_SCOPE_ACTION, HOLD_SCOPE_ALL, AuditHold
from app.services.audit_archive import LocalFileArchiveAdapter, NullArchiveAdapter, batch_checksum
from app.services.audit_retention import get_or_create_retention_config, run_retention_job


@pytest.fixture()
def actor(db_session) -> User:
    u = User(
        entra_object_id="ret-oid", email="ret@example.com", email_normalized="ret@example.com",
        display_name="Ret Actor", is_portal_admin=True,
    )
    db_session.add(u)
    db_session.commit()
    return u


def _seed_events(db, actor_id, *, count, action, age_days):
    ts = datetime.now(UTC) - timedelta(days=age_days)
    for i in range(count):
        db.add(
            AuditEvent(
                actor_user_id=actor_id, action=action, correlation_id=f"c{i}",
                target_type="user", target_id="t", details={"i": i}, created_at=ts,
            )
        )
    db.commit()


def _settings(tmp_path, *, job=False, adapter=True) -> Settings:
    return Settings(
        environment="dev",
        database_url="sqlite:///:memory:",
        audit_retention_job_enabled=job,
        audit_archive_local_dir=str(tmp_path) if adapter else "",
    )


def _events(db, action):
    return db.query(AuditEvent).filter(AuditEvent.action == action).count()


# --- adapter --------------------------------------------------------------- #


def test_local_adapter_writes_verifiable_ndjson(tmp_path):
    a = LocalFileArchiveAdapter(str(tmp_path))
    recs = [{"id": "1", "x": 1}, {"id": "2", "x": 2}]
    r = a.write_batch(recs)
    assert r.written and r.count == 2
    assert a.verify(r, recs) is True
    # tamper -> verify fails
    assert a.verify(r, [*recs, {"id": "3"}]) is False


def test_null_adapter_writes_nothing(tmp_path):
    a = NullArchiveAdapter()
    recs = [{"id": "1"}]
    r = a.write_batch(recs)
    assert r.written is False and r.location == "" and r.checksum == batch_checksum(recs)


# --- dry run -------------------------------------------------------------- #


def test_dry_run_reports_candidates_and_touches_nothing(db_session, actor, tmp_path):
    # admin class: hot 365 + cold 2190 => eligible past ~2555 days
    _seed_events(db_session, actor.id, count=5, action="role.granted", age_days=3000)
    _seed_events(db_session, actor.id, count=3, action="role.granted", age_days=10)
    before = db_session.query(AuditEvent).count()

    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=False), actor_user_id=actor.id, dry_run=True,
    )
    assert res.dry_run is True
    assert res.candidates_considered == 5
    assert res.purged_count == 0
    assert res.archive_verified is True  # null adapter's checksum is self-consistent
    assert db_session.query(AuditEvent).count() == before + 1  # only the audit_retention.dry_run row
    assert _events(db_session, "audit_retention.dry_run") == 1


# --- live run gating ----------------------------------------------------- #


def test_live_run_refused_when_job_disabled(db_session, actor, tmp_path):
    _seed_events(db_session, actor.id, count=2, action="role.granted", age_days=3000)
    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=False), actor_user_id=actor.id, dry_run=False,
    )
    assert res.purged_count == 0
    assert "AUDIT_RETENTION_JOB_ENABLED" in res.refused_reason
    assert _events(db_session, "audit_retention.refused") == 1
    assert _events(db_session, "role.granted") == 2  # nothing deleted


def test_live_run_refused_when_cold_not_enabled_on_config(db_session, actor, tmp_path):
    _seed_events(db_session, actor.id, count=2, action="role.granted", age_days=3000)
    # config.cold_enabled defaults False
    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=True), actor_user_id=actor.id, dry_run=False,
    )
    assert "cold_enabled" in res.refused_reason
    assert _events(db_session, "role.granted") == 2


def test_live_run_refused_when_no_adapter_configured(db_session, actor, tmp_path):
    _seed_events(db_session, actor.id, count=2, action="role.granted", age_days=3000)
    cfg = get_or_create_retention_config(db_session)
    cfg.cold_enabled = True
    db_session.commit()
    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=True, adapter=False), actor_user_id=actor.id, dry_run=False,
    )
    assert "archive destination" in res.refused_reason.lower() or "AUDIT_ARCHIVE_LOCAL_DIR" in res.refused_reason
    assert _events(db_session, "role.granted") == 2


# --- live run: archive + verify + purge -------------------------------- #


@pytest.fixture()
def ready(db_session, actor):
    cfg = get_or_create_retention_config(db_session)
    cfg.cold_enabled = True
    db_session.commit()
    return actor


def test_live_run_archives_verifies_and_purges_only_eligible_rows(db_session, ready, tmp_path):
    _seed_events(db_session, ready.id, count=4, action="role.granted", age_days=3000)  # eligible
    _seed_events(db_session, ready.id, count=2, action="role.granted", age_days=100)   # inside hot
    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=True), actor_user_id=ready.id, dry_run=False,
    )
    assert res.archive_verified is True
    assert res.archived_count == 4
    assert res.purged_count == 4
    assert _events(db_session, "role.granted") == 2  # the recent ones survive
    assert _events(db_session, "audit_retention.archived") == 1
    assert _events(db_session, "audit_retention.purged") == 1
    # the NDJSON file exists and has 4 lines
    import pathlib
    files = list(pathlib.Path(tmp_path).rglob("*.ndjson"))
    assert len(files) == 1
    assert files[0].read_text().strip().count("\n") == 3


def test_active_hold_by_action_scope_exempts_rows_from_purge(db_session, ready, tmp_path):
    _seed_events(db_session, ready.id, count=3, action="role.granted", age_days=3000)
    _seed_events(db_session, ready.id, count=2, action="role.revoked", age_days=3000)
    db_session.add(
        AuditHold(scope_kind=HOLD_SCOPE_ACTION, scope_value="role.granted", reason="litigation",
                  placed_by_user_id=ready.id, placed_at=datetime.now(UTC))
    )
    db_session.commit()

    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=True), actor_user_id=ready.id, dry_run=False,
    )
    assert res.held_excluded == 3
    assert res.purged_count == 2  # only role.revoked
    assert _events(db_session, "role.granted") == 3  # all held rows survive
    assert _events(db_session, "role.revoked") == 0


def test_hold_all_scope_blocks_every_purge(db_session, ready, tmp_path):
    _seed_events(db_session, ready.id, count=5, action="role.granted", age_days=3000)
    db_session.add(
        AuditHold(scope_kind=HOLD_SCOPE_ALL, scope_value="", reason="freeze everything",
                  placed_by_user_id=ready.id, placed_at=datetime.now(UTC))
    )
    db_session.commit()
    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=True), actor_user_id=ready.id, dry_run=False,
    )
    assert res.purged_count == 0
    assert res.held_excluded == 5
    assert _events(db_session, "role.granted") == 5


def test_released_hold_no_longer_blocks(db_session, ready, tmp_path):
    _seed_events(db_session, ready.id, count=3, action="role.granted", age_days=3000)
    h = AuditHold(scope_kind=HOLD_SCOPE_ALL, scope_value="", reason="temp",
                  placed_by_user_id=ready.id, placed_at=datetime.now(UTC))
    db_session.add(h)
    db_session.commit()
    h.released_at = datetime.now(UTC)
    db_session.commit()
    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=True), actor_user_id=ready.id, dry_run=False,
    )
    assert res.purged_count == 3


def test_purge_refused_when_archive_verification_fails(db_session, ready, tmp_path, monkeypatch):
    _seed_events(db_session, ready.id, count=3, action="role.granted", age_days=3000)
    import app.services.audit_retention as mod
    real_get = mod.get_archive_adapter

    class _BadAdapter(LocalFileArchiveAdapter):
        def verify(self, result, records):
            return False

    monkeypatch.setattr(mod, "get_archive_adapter", lambda base: _BadAdapter(base))
    res = run_retention_job(
        db_session, settings=_settings(tmp_path, job=True), actor_user_id=ready.id, dry_run=False,
    )
    assert res.archive_verified is False
    assert res.purged_count == 0
    assert "verification failed" in res.refused_reason
    assert _events(db_session, "role.granted") == 3  # nothing deleted
    assert _events(db_session, "audit_retention.archive_verify_failed") == 1
    monkeypatch.setattr(mod, "get_archive_adapter", real_get)


def test_job_is_idempotent_second_run_is_a_clean_noop(db_session, ready, tmp_path):
    _seed_events(db_session, ready.id, count=3, action="role.granted", age_days=3000)
    s = _settings(tmp_path, job=True)
    first = run_retention_job(db_session, settings=s, actor_user_id=ready.id, dry_run=False)
    assert first.purged_count == 3
    second = run_retention_job(db_session, settings=s, actor_user_id=ready.id, dry_run=False)
    assert second.purged_count == 0
    assert second.candidates_considered == 0
    assert second.refused_reason is None
