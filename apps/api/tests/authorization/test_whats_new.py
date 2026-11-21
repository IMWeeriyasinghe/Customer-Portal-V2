"""
GET /api/v1/me/whats-new and POST /api/v1/me/whats-new/ack (2.22.0).

Confirms the announcement list is filtered server-side by the effective
identity's permissions, relationships and Client Services eligibility;
that it never carries client identifiers; and that acknowledgement is
per real user, idempotent, limited to visible ids, refused during View-As
and independent of tour state.
"""

import pytest

from app.core.config import Settings, get_settings
from app.main import app
from app.models import UserClientAssignment
from app.models.announcement_read import UserAnnouncementRead
from app.models.assignment import CLIENT_USER
from app.models.rbac import UserPermissionGrant
from app.models.tour_state import UserTourState

CLIENT_FACING = {
    "wn-2.20.0-branded-merchandise",
    "wn-2.19.0-merchandise-details",
    "wn-2.18.0-custom-merchandise",
    "wn-2.17.0-merchandise-requests",
    "wn-2.16.0-brochures",
}
EVERYONE = {
    "wn-2.15.0-leave-balances",
    "wn-2.14.0-tours-and-guide",
    "wn-2.22.0-whats-new",
    "wn-2.24.0-search-and-new-for-you",
}
# Published after the notification baseline (2.21.0): the only ids that can count as unread today.
POST_BASELINE = {"wn-2.22.0-whats-new", "wn-2.24.0-search-and-new-for-you"}
MANAGEMENT = {
    "wn-2.20.0-catalogue-management",
    "wn-2.18.0-view-as-client-services",
    "wn-2.17.0-merchandise-requests-management",
    "wn-2.16.0-client-documents-management",
    "wn-2.13.0-entra-match",
    "wn-2.11.0-access-lookup-suggestions",
    "wn-2.10.0-access-lookup",
    "wn-2.10.0-team-assignments",
}


@pytest.fixture()
def settings_override():
    holder = {"settings": Settings(environment="test", app_version="2.24.0", hubspot_transport="null")}
    app.dependency_overrides[get_settings] = lambda: holder["settings"]
    yield holder
    app.dependency_overrides.pop(get_settings, None)


def _ids(body) -> set[str]:
    return {f["id"] for r in body["releases"] for f in r["features"]}


def _get(client, headers=None):
    r = client.get("/api/v1/me/whats-new", headers=headers or {})
    assert r.status_code == 200, r.text
    return r.json()


def _grant(seeded, user_key, key):
    db = seeded["db"]
    db.add(UserPermissionGrant(user_id=seeded["users"][user_key].id, permission_key=key, reason="test"))
    db.commit()


def _view_as(admin_client, target_user_id):
    resp = admin_client.post("/api/v1/admin/view-as", json={"target_user_id": str(target_user_id), "reason": "QA"})
    assert resp.status_code == 201, resp.text
    return {"X-View-As-Session": resp.json()["session_key"]}


# --------------------------------------------------------------------------- #
# Visibility matrix                                                           #
# --------------------------------------------------------------------------- #
def test_unauthenticated_is_rejected(client_factory, settings_override):
    c = client_factory(None)
    assert c.get("/api/v1/me/whats-new").status_code == 401
    assert c.post("/api/v1/me/whats-new/ack", json={"all": True}).status_code == 401


@pytest.mark.parametrize("user_key", ["client_user_a", "manager_wide_a"])
def test_client_user_and_manager_see_client_facing_updates_only(client_factory, settings_override, user_key):
    ids = _ids(_get(client_factory(user_key)))
    assert ids == CLIENT_FACING | EVERYONE
    assert not ids & MANAGEMENT


def test_diji_cs_sees_brochures_but_not_merchandise_or_admin(client_factory, settings_override):
    ids = _ids(_get(client_factory("diji_cs_ab")))
    # Diji CS is brochure-eligible but never merchandise-eligible (the same
    # rule /me.client_services and the merchandise endpoint enforce).
    assert ids == {"wn-2.16.0-brochures"} | EVERYONE


def test_diji_cs_does_not_get_admin_announcements_until_granted(client_factory, seeded, settings_override):
    assert "wn-2.17.0-merchandise-requests-management" not in _ids(_get(client_factory("diji_cs_ab")))
    _grant(seeded, "diji_cs_ab", "merchandise_requests.view")
    ids = _ids(_get(client_factory("diji_cs_ab")))
    assert "wn-2.17.0-merchandise-requests-management" in ids
    # One grant unlocks exactly its own announcement, nothing else administrative.
    assert ids & MANAGEMENT == {"wn-2.17.0-merchandise-requests-management"}


def test_portal_admin_sees_management_but_not_customer_only_services(client_factory, settings_override):
    ids = _ids(_get(client_factory("admin")))
    assert MANAGEMENT <= ids
    # Role breadth never makes an administrator a merchandise/brochure customer.
    assert not ids & CLIENT_FACING


def test_user_without_relationships_sees_only_general_updates(client_factory, settings_override):
    assert _ids(_get(client_factory("no_relationship"))) == EVERYONE


def test_overlapping_assignments_union_their_announcements(client_factory, seeded, settings_override):
    db = seeded["db"]
    db.add(
        UserClientAssignment(
            user_id=seeded["users"]["diji_cs_ab"].id,
            client_id=seeded["clients"]["c"].id,
            assignment_type=CLIENT_USER,
        )
    )
    db.commit()
    ids = _ids(_get(client_factory("diji_cs_ab")))
    # Client User on C makes merchandise available; Diji CS on A/B adds nothing administrative.
    assert ids == CLIENT_FACING | EVERYONE


def test_revoked_permission_removes_the_announcement(client_factory, seeded, settings_override):
    _grant(seeded, "client_user_a", "merchandise_catalogue.view")
    assert "wn-2.20.0-catalogue-management" in _ids(_get(client_factory("client_user_a")))
    db = seeded["db"]
    # ORM delete (not a bulk query delete) so the per-session permission cache is invalidated, as a real revoke is.
    for grant in db.query(UserPermissionGrant).filter(
        UserPermissionGrant.permission_key == "merchandise_catalogue.view"
    ):
        db.delete(grant)
    db.commit()
    assert "wn-2.20.0-catalogue-management" not in _ids(_get(client_factory("client_user_a")))


def test_feature_flag_off_hides_the_announcements(client_factory, settings_override):
    settings_override["settings"] = Settings(
        environment="test", app_version="2.24.0", hubspot_transport="null", merchandise_requests_enabled=False
    )
    ids = _ids(_get(client_factory("client_user_a")))
    assert not ids & {i for i in CLIENT_FACING if "merchandise" in i}
    assert "wn-2.16.0-brochures" in ids
    admin_ids = _ids(_get(client_factory("admin")))
    assert "wn-2.17.0-merchandise-requests-management" not in admin_ids
    assert "wn-2.20.0-catalogue-management" not in admin_ids


def test_release_newer_than_running_version_is_never_announced(client_factory, settings_override):
    settings_override["settings"] = Settings(environment="test", app_version="2.15.0", hubspot_transport="null")
    body = _get(client_factory("client_user_a"))
    assert [r["version"] for r in body["releases"]] == ["2.15.0", "2.14.0"]


def test_environment_specific_release_dates(client_factory, settings_override):
    # A validated prod Settings needs real Entra/SQL config; the date logic only reads `environment`.
    settings_override["settings"] = settings_override["settings"].model_copy(update={"environment": "prod"})
    dates = {r["version"]: r["released_on"] for r in _get(client_factory("client_user_a"))["releases"]}
    assert dates["2.15.0"] == "2026-11-16"
    assert dates["2.14.0"] == "2026-10-14"
    # Not recorded for Production (Dev-only so far): no date is invented.
    assert dates["2.16.0"] is None


def test_response_never_carries_client_identity_or_rules(client_factory, seeded, settings_override):
    r = client_factory("diji_cs_ab").get("/api/v1/me/whats-new")
    text = r.text
    for c in seeded["clients"].values():
        assert str(c.id) not in text
        assert c.name not in text
    for leaked in ("permission", "applies", "client_ids", "requires_settings"):
        assert leaked not in text


def test_releases_are_newest_first_without_duplicates(client_factory, settings_override):
    body = _get(client_factory("admin"))
    versions = [tuple(int(p) for p in r["version"].split(".")) for r in body["releases"]]
    assert versions == sorted(versions, reverse=True)
    all_ids = [f["id"] for r in body["releases"] for f in r["features"]]
    assert len(all_ids) == len(set(all_ids))


# --------------------------------------------------------------------------- #
# View-As                                                                     #
# --------------------------------------------------------------------------- #
def test_view_as_shows_the_targets_announcements_read_only(client_factory, seeded, settings_override):
    admin = client_factory("admin")
    headers = _view_as(admin, seeded["users"]["client_user_a"].id)
    body = _get(admin, headers)
    assert _ids(body) == CLIENT_FACING | EVERYONE
    assert body["read_only"] is True
    assert body["unread_count"] == 0
    assert not any(f["is_new"] for r in body["releases"] for f in r["features"])


def test_view_as_cannot_acknowledge_for_anyone(client_factory, seeded, settings_override):
    admin = client_factory("admin")
    headers = _view_as(admin, seeded["users"]["client_user_a"].id)
    r = admin.post("/api/v1/me/whats-new/ack", json={"all": True}, headers=headers)
    assert r.status_code == 403
    assert seeded["db"].query(UserAnnouncementRead).count() == 0


# --------------------------------------------------------------------------- #
# Read state                                                                  #
# --------------------------------------------------------------------------- #
def test_unread_count_counts_only_visible_new_announcements(client_factory, settings_override):
    body = _get(client_factory("client_user_a"))
    new = [f for r in body["releases"] for f in r["features"] if f["is_new"]]
    assert body["unread_count"] == len(new)
    assert {f["id"] for f in new} <= CLIENT_FACING | EVERYONE


def test_ack_is_idempotent_and_per_user(client_factory, seeded, settings_override):
    c = client_factory("client_user_a")
    for _ in range(3):
        r = c.post("/api/v1/me/whats-new/ack", json={"announcement_ids": ["wn-2.16.0-brochures"]})
        assert r.status_code == 200
        assert r.json()["acknowledged"] == ["wn-2.16.0-brochures"]
    rows = seeded["db"].query(UserAnnouncementRead).all()
    assert len(rows) == 1
    assert rows[0].user_id == seeded["users"]["client_user_a"].id
    feature = next(f for r in _get(c)["releases"] for f in r["features"] if f["id"] == "wn-2.16.0-brochures")
    assert feature["is_read"] is True and feature["is_new"] is False
    # Another user's state is untouched.
    other = next(
        f
        for r in _get(client_factory("manager_wide_a"))["releases"]
        for f in r["features"]
        if f["id"] == "wn-2.16.0-brochures"
    )
    assert other["is_read"] is False


def test_ack_ignores_ids_the_caller_cannot_see(client_factory, seeded, settings_override):
    c = client_factory("client_user_a")
    r = c.post(
        "/api/v1/me/whats-new/ack",
        json={"announcement_ids": ["wn-2.13.0-entra-match", "does-not-exist", "wn-2.15.0-leave-balances"]},
    )
    assert r.status_code == 200
    assert r.json()["acknowledged"] == ["wn-2.15.0-leave-balances"]
    stored = {row.announcement_id for row in seeded["db"].query(UserAnnouncementRead).all()}
    assert stored == {"wn-2.15.0-leave-balances"}


def test_mark_all_read_clears_the_unread_count(client_factory, settings_override):
    c = client_factory("client_user_a")
    r = c.post("/api/v1/me/whats-new/ack", json={"all": True})
    assert r.status_code == 200
    assert r.json()["unread_count"] == 0
    assert _get(c)["unread_count"] == 0


def test_newly_granted_feature_is_unread_again_after_mark_all(client_factory, seeded, settings_override):
    c = client_factory("client_user_a")
    c.post("/api/v1/me/whats-new/ack", json={"all": True})
    _grant(seeded, "client_user_a", "merchandise_catalogue.manage")
    feature = next(
        f for r in _get(c)["releases"] for f in r["features"] if f["id"] == "wn-2.20.0-catalogue-management"
    )
    assert feature["is_read"] is False


def test_ack_and_tour_state_are_independent(client_factory, seeded, settings_override):
    c = client_factory("client_user_a")
    c.post("/api/v1/me/whats-new/ack", json={"announcement_ids": ["wn-2.14.0-tours-and-guide"]})
    assert seeded["db"].query(UserTourState).count() == 0
    c.post("/api/v1/me/tours/release-2.14.0-product-tours-help", json={"status": "completed"})
    seeded["db"].query(UserAnnouncementRead).delete()
    seeded["db"].commit()
    feature = next(f for r in _get(c)["releases"] for f in r["features"] if f["id"] == "wn-2.14.0-tours-and-guide")
    assert feature["is_read"] is False


def test_ack_body_is_bounded(client_factory, settings_override):
    r = client_factory("client_user_a").post(
        "/api/v1/me/whats-new/ack", json={"announcement_ids": [f"x{i}" for i in range(201)]}
    )
    assert r.status_code == 422


# --------------------------------------------------------------------------- #
# Publication baseline and persistence (2.24.0)                               #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("user_key", ["client_user_a", "manager_wide_a", "diji_cs_ab", "admin", "no_relationship"])
def test_only_post_baseline_announcements_are_unread_for_existing_users(
    client_factory, settings_override, user_key
):
    body = _get(client_factory(user_key))
    new_ids = {f["id"] for r in body["releases"] for f in r["features"] if f["is_new"]}
    assert new_ids == POST_BASELINE
    assert body["unread_count"] == len(POST_BASELINE)
    # The whole history is still browsable, just never counted.
    assert len(_ids(body)) > len(POST_BASELINE)


def test_unread_state_survives_time_passing_and_later_sessions(client_factory, settings_override, monkeypatch):
    import app.api.v1.me as me_module

    class _Future:
        @staticmethod
        def now(tz=None):
            from datetime import UTC, datetime

            return datetime(2030, 1, 1, tzinfo=UTC)

    monkeypatch.setattr(me_module, "datetime", _Future)
    # A "later login" is just another request: nothing time-based clears unread.
    for _ in range(2):
        assert _get(client_factory("client_user_a"))["unread_count"] == len(POST_BASELINE)


def test_unread_counts_are_per_user(client_factory, settings_override):
    c = client_factory("client_user_a")
    c.post("/api/v1/me/whats-new/ack", json={"announcement_ids": ["wn-2.22.0-whats-new"]})
    assert _get(c)["unread_count"] == 1
    assert _get(client_factory("manager_wide_a"))["unread_count"] == len(POST_BASELINE)


def test_acknowledging_history_does_not_change_the_unread_count(client_factory, settings_override):
    c = client_factory("client_user_a")
    r = c.post("/api/v1/me/whats-new/ack", json={"announcement_ids": ["wn-2.15.0-leave-balances"]})
    assert r.status_code == 200
    assert r.json()["unread_count"] == len(POST_BASELINE)
