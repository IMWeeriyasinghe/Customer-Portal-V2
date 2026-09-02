"""
The Derived Access Control Centre admin endpoints
(/api/v1/admin/derived-access/{status,preview,reconcile,activate,pause,
auto-maintenance,emergency-rollback}).

Proves: admin-only; the guided order is enforced server-side (not just in
the UI); the Production activation confirmation phrase is required; and
each action moves the plain-English status as expected.
"""
import pytest

from app.core.config import get_settings

BASE = "/api/v1/admin/derived-access"


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _status(client) -> dict:
    r = client.get(f"{BASE}/status")
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------
# Admin-only
# --------------------------------------------------------------------------


def test_every_endpoint_rejects_a_non_admin(seeded, client_factory):
    c = client_factory("client_user_a")
    assert c.get(f"{BASE}/status").status_code == 403
    assert c.post(f"{BASE}/preview").status_code == 403
    assert c.post(f"{BASE}/reconcile").status_code == 403
    assert c.post(f"{BASE}/activate", json={}).status_code == 403
    assert c.post(f"{BASE}/pause").status_code == 403
    assert c.post(f"{BASE}/auto-maintenance", json={"enabled": True}).status_code == 403
    assert c.post(f"{BASE}/emergency-rollback").status_code == 403


# --------------------------------------------------------------------------
# Status
# --------------------------------------------------------------------------


def test_status_starts_as_reconciliation_required(seeded, client_factory):
    body = _status(client_factory("admin"))
    assert body["display_state"] == "Reconciliation required"
    assert body["phase"] == "NEW"
    assert body["read_enabled"] is False
    assert body["can_preview"] is True
    assert body["can_reconcile"] is True
    assert body["can_activate"] is False  # nothing reconciled yet
    assert body["can_pause"] is False
    assert body["can_enable_auto_maintenance"] is False
    assert body["view_as_active"] is False
    assert body["activation_confirmation_phrase"] == ""  # not prod


def test_status_can_flags_track_the_phase(seeded, client_factory):
    admin = client_factory("admin")
    admin.post(f"{BASE}/reconcile")
    s = _status(admin)
    assert (s["can_activate"], s["can_pause"], s["can_emergency_rollback"]) == (True, False, False)

    admin.post(f"{BASE}/activate", json={})
    s = _status(admin)
    assert s["can_activate"] is False
    assert s["can_pause"] is True
    assert s["can_enable_auto_maintenance"] is True
    assert s["can_emergency_rollback"] is True

    admin.post(f"{BASE}/auto-maintenance", json={"enabled": True})
    s = _status(admin)
    assert s["can_enable_auto_maintenance"] is False  # already on

    admin.post(f"{BASE}/pause")
    s = _status(admin)
    assert s["can_activate"] is True
    assert s["can_pause"] is False


def test_mutating_endpoints_are_blocked_during_view_as(seeded, client_factory):
    admin = client_factory("admin")
    target = seeded["users"]["client_user_a"]  # has a real client relationship -> eligible target
    start = admin.post("/api/v1/admin/view-as", json={"target_user_id": str(target.id), "reason": "support"})
    assert start.status_code == 201, start.text
    key = start.json()["session_key"]
    h = {"X-View-As-Session": key}

    for path, body in [
        (f"{BASE}/preview", None),
        (f"{BASE}/reconcile", None),
        (f"{BASE}/activate", {}),
        (f"{BASE}/pause", None),
        (f"{BASE}/auto-maintenance", {"enabled": True}),
        (f"{BASE}/emergency-rollback", None),
    ]:
        r = admin.post(path, headers=h, json=body) if body is not None else admin.post(path, headers=h)
        assert r.status_code == 403, f"{path} should be blocked during View-As, got {r.status_code}"

    # status is read-only: still 200, but it reports the block
    s = admin.get(f"{BASE}/status", headers=h)
    assert s.status_code == 200
    body = s.json()
    assert body["view_as_active"] is True
    assert body["can_reconcile"] is False
    assert body["can_preview"] is False


# --------------------------------------------------------------------------
# Guided order is enforced by the backend
# --------------------------------------------------------------------------


def test_activate_before_reconcile_is_forbidden(seeded, client_factory):
    admin = client_factory("admin")
    r = admin.post(f"{BASE}/activate", json={})
    assert r.status_code == 403
    assert "reconcile" in r.text.lower()


def test_enable_auto_maintenance_before_activate_is_forbidden(seeded, client_factory):
    admin = client_factory("admin")
    admin.post(f"{BASE}/reconcile")
    r = admin.post(f"{BASE}/auto-maintenance", json={"enabled": True})
    assert r.status_code == 403


def test_preview_does_not_change_state(seeded, client_factory):
    admin = client_factory("admin")
    r = admin.post(f"{BASE}/preview")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reconcile_result"] is not None
    assert body["reconcile_result"]["status"] == "dry_run"
    assert body["status"]["phase"] == "NEW"  # unchanged


def test_reconcile_returns_a_result_payload(seeded, client_factory):
    admin = client_factory("admin")
    r = admin.post(f"{BASE}/reconcile")
    assert r.status_code == 200, r.text
    rr = r.json()["reconcile_result"]
    assert rr["status"] == "applied"
    for key in ("users_reconciled", "created", "revoked"):
        assert key in rr


def test_disable_auto_maintenance_is_always_allowed_and_idempotent(seeded, client_factory):
    admin = client_factory("admin")
    admin.post(f"{BASE}/reconcile")
    admin.post(f"{BASE}/activate", json={})
    admin.post(f"{BASE}/auto-maintenance", json={"enabled": True})

    r = admin.post(f"{BASE}/auto-maintenance", json={"enabled": False})
    assert r.status_code == 200, r.text
    s = r.json()["status"]
    assert s["auto_maintenance_enabled"] is False
    assert s["phase"] == "ACTIVE"
    assert "disabled" in r.json()["message"].lower()

    # second identical call: still 200, still off
    r = admin.post(f"{BASE}/auto-maintenance", json={"enabled": False})
    assert r.status_code == 200
    assert r.json()["status"]["auto_maintenance_enabled"] is False


def test_noop_transitions_return_200(seeded, client_factory):
    admin = client_factory("admin")
    admin.post(f"{BASE}/reconcile")  # phase RECONCILED

    r = admin.post(f"{BASE}/pause")  # not ACTIVE -> no-op
    assert r.status_code == 200
    assert r.json()["status"]["phase"] == "RECONCILED"

    r = admin.post(f"{BASE}/emergency-rollback")  # nothing to roll back -> no-op
    assert r.status_code == 200
    assert r.json()["status"]["phase"] == "RECONCILED"


def test_reconcile_still_works_under_emergency_disable(seeded, client_factory, monkeypatch):
    monkeypatch.setenv("DERIVED_ACCESS_EMERGENCY_DISABLE", "true")
    get_settings.cache_clear()
    admin = client_factory("admin")

    s = _status(admin)
    assert s["emergency_disable_active"] is True
    assert s["can_reconcile"] is True
    assert s["can_activate"] is False

    r = admin.post(f"{BASE}/reconcile")
    assert r.status_code == 200, r.text

    # Activate is refused while the override is set
    r = admin.post(f"{BASE}/activate", json={})
    assert r.status_code == 403


def test_full_happy_path_preview_reconcile_activate_auto(seeded, client_factory):
    admin = client_factory("admin")

    admin.post(f"{BASE}/preview")
    assert _status(admin)["phase"] == "NEW"

    r = admin.post(f"{BASE}/reconcile")
    assert r.status_code == 200, r.text
    assert r.json()["status"]["phase"] == "RECONCILED"
    assert _status(admin)["can_activate"] is True

    r = admin.post(f"{BASE}/activate", json={})
    assert r.status_code == 200, r.text
    s = r.json()["status"]
    assert s["phase"] == "ACTIVE"
    assert s["read_enabled"] is True
    assert s["display_state"] == "Active"

    r = admin.post(f"{BASE}/auto-maintenance", json={"enabled": True})
    assert r.status_code == 200, r.text
    s = r.json()["status"]
    assert s["auto_maintenance_enabled"] is True
    assert s["sync_reconcile_enabled"] is True
    assert s["login_reconcile_enabled"] is True


def test_pause_keeps_grants_and_clears_auto_then_reactivates(seeded, client_factory):
    admin = client_factory("admin")
    admin.post(f"{BASE}/reconcile")
    admin.post(f"{BASE}/activate", json={})
    admin.post(f"{BASE}/auto-maintenance", json={"enabled": True})

    r = admin.post(f"{BASE}/pause")
    assert r.status_code == 200, r.text
    s = r.json()["status"]
    assert s["phase"] == "PAUSED"
    assert s["display_state"] == "Paused"
    assert s["auto_maintenance_enabled"] is False
    assert s["read_enabled"] is False

    r = admin.post(f"{BASE}/activate", json={})
    assert r.status_code == 200
    assert r.json()["status"]["phase"] == "ACTIVE"
    assert r.json()["status"]["auto_maintenance_enabled"] is False  # not silently restored


def test_emergency_rollback_pauses_and_disables_auto(seeded, client_factory):
    admin = client_factory("admin")
    admin.post(f"{BASE}/reconcile")
    admin.post(f"{BASE}/activate", json={})
    admin.post(f"{BASE}/auto-maintenance", json={"enabled": True})

    r = admin.post(f"{BASE}/emergency-rollback")
    assert r.status_code == 200, r.text
    s = r.json()["status"]
    assert s["phase"] == "PAUSED"
    assert s["auto_maintenance_enabled"] is False


# --------------------------------------------------------------------------
# Production activation confirmation phrase
# --------------------------------------------------------------------------


def test_production_activation_requires_the_confirmation_phrase(seeded, client_factory, monkeypatch):
    # A real ENVIRONMENT=prod would need full Entra/Azure-SQL config to
    # even build Settings, so force the production branch directly.
    monkeypatch.setattr("app.api.v1.admin._is_production", lambda _s: True)
    admin = client_factory("admin")
    admin.post(f"{BASE}/reconcile")

    r = admin.post(f"{BASE}/activate", json={})
    assert r.status_code == 400
    assert "confirmation phrase" in r.text.lower()

    r = admin.post(f"{BASE}/activate", json={"confirmation": "  ACTIVATE DERIVED ACCESS IN PRODUCTION  "})
    assert r.status_code == 200, r.text
    assert r.json()["status"]["phase"] == "ACTIVE"


def test_wrong_confirmation_phrase_is_rejected_in_production(seeded, client_factory, monkeypatch):
    monkeypatch.setattr("app.api.v1.admin._is_production", lambda _s: True)
    admin = client_factory("admin")
    admin.post(f"{BASE}/reconcile")
    r = admin.post(f"{BASE}/activate", json={"confirmation": "activate"})
    assert r.status_code == 400
    assert _status(admin)["phase"] == "RECONCILED"  # not activated
