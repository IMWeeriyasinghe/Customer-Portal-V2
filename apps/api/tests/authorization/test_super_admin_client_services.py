"""
v2.29.0: Portal Super Administrator in Client Services, and role-only
administrators in admin-wide branches.

- A Super Administrator (no client relationship of their own) may submit a
  merchandise request for any ACTIVE EXTERNAL client, chosen explicitly per
  request and enforced server-side; the request is recorded under the real
  actor. Ordinary Portal Administrators are deliberately unchanged (no
  submission), as are Client Users/Managers, View-As and the feature flag.
- A Super/Administrator held only as a ROLE (no legacy is_portal_admin
  column) gets the same admin-wide data branches as the column.
HubSpot is always faked here; no ticket or email leaves the process.
"""

import uuid
from datetime import UTC, datetime

import pytest

from app.api.v1.merchandise import get_transport
from app.core.config import Settings, get_settings
from app.main import app
from app.models.client import Client
from app.models.merchandise_request import MerchandiseRequest
from app.models.rbac import (
    PERM_MERCHANDISE_REQUESTS_SUBMIT,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    UserRole,
)
from app.models.user import User
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue
from app.services.client_services import merchandise_eligible_client_ids
from app.services.content_applicability import Applicability, applies
from app.services.permissions import PermissionSet
from app.services.scope import Scope


class FakeTransport:
    name = "hubspot"

    def __init__(self):
        self.created: list = []

    def create_ticket(self, draft):
        self.created.append(draft)
        return "9001"

    def find_ticket_by_reference(self, reference):
        return None


@pytest.fixture()
def fake():
    transport = FakeTransport()
    app.dependency_overrides[get_transport] = lambda: transport
    yield transport
    app.dependency_overrides.pop(get_transport, None)


@pytest.fixture()
def settings_override():
    settings = Settings(
        environment="test", hubspot_transport="null", merchandise_max_requests_per_user_per_hour=10
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


@pytest.fixture()
def sa(seeded):
    """Adds a role-only Super Administrator, a role-only ordinary Administrator
    and three clients that must never be selectable (inactive, internal bench,
    needs-review)."""
    db = seeded["db"]
    seed_rbac_catalogue(db)
    sup = User(entra_object_id="sa-oid", email="super@example.com", email_normalized="super@example.com")
    role_admin = User(entra_object_id="ra-oid", email="ra@example.com", email_normalized="ra@example.com")
    db.add_all([sup, role_admin])
    db.flush()
    for user, key in ((sup, ROLE_PORTAL_SUPER_ADMINISTRATOR), (role_admin, ROLE_PORTAL_ADMINISTRATOR)):
        db.add(UserRole(user_id=user.id, role_id=get_role_by_key(db, key).id, granted_at=datetime.now(UTC)))
    inactive = Client(name="Dormant Ltd", name_normalized="dormantltd", source_key="dormant", is_active=False)
    bench = Client(
        name="Bench",
        name_normalized="bench",
        source_key="bench",
        is_internal_bench=True,
        classification="internal",
    )
    review = Client(
        name="Unsure Co", name_normalized="unsureco", source_key="unsure", classification="needs_review"
    )
    db.add_all([inactive, bench, review])
    db.commit()
    seeded["users"]["super"] = sup
    seeded["users"]["role_admin"] = role_admin
    seeded["clients"].update({"inactive": inactive, "bench": bench, "review": review})
    return seeded


def _body(client_id=None, key=None):
    body = {"item_key": "gift_hamper", "comment": "For the offsite", "idempotency_key": str(key or uuid.uuid4())}
    if client_id is not None:
        body["client_id"] = str(client_id)
    return body


def _post(c, body, headers=None):
    return c.post("/api/v1/merchandise/requests", json=body, headers=headers or {})


def _external(sa):
    return sorted(str(sa["clients"][k].id) for k in ("a", "b", "c"))


# --------------------------------------------------------------------------- #
# Super Administrator: explicit client selection                              #
# --------------------------------------------------------------------------- #
def test_super_admin_sees_every_active_external_client_and_must_choose(sa, client_factory, settings_override):
    c = client_factory("super")
    assert sorted(c.get("/api/v1/me").json()["client_services"]["merchandise"]) == _external(sa)
    body = c.get("/api/v1/merchandise/catalogue").json()
    assert body["client_selection_required"] is True
    assert body["read_only"] is False
    assert sorted(x["id"] for x in body["eligible_clients"]) == _external(sa)


def test_super_admin_submits_for_the_selected_client_as_themselves(sa, client_factory, fake, settings_override):
    resp = _post(client_factory("super"), _body(sa["clients"]["b"].id))
    assert resp.status_code == 201, resp.text
    row = sa["db"].query(MerchandiseRequest).one()
    assert row.client_id == sa["clients"]["b"].id
    assert row.requester_user_id == sa["users"]["super"].id


def test_super_admin_without_a_client_is_422(sa, client_factory, fake, settings_override):
    assert _post(client_factory("super"), _body()).status_code == 422
    assert sa["db"].query(MerchandiseRequest).count() == 0


@pytest.mark.parametrize("client_key", ["inactive", "bench", "review", None])
def test_super_admin_cannot_choose_an_ineligible_client(sa, client_factory, fake, settings_override, client_key):
    client_id = sa["clients"][client_key].id if client_key else uuid.uuid4()
    assert _post(client_factory("super"), _body(client_id)).status_code == 404
    assert sa["db"].query(MerchandiseRequest).count() == 0
    assert fake.created == []


def test_super_admin_artwork_upload_is_bound_to_an_eligible_client(sa, client_factory, settings_override):
    c = client_factory("super")
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    bad = c.post(
        "/api/v1/merchandise/artwork",
        data={"client_id": str(sa["clients"]["inactive"].id)},
        files={"file": ("logo.png", png, "image/png")},
    )
    assert bad.status_code == 404


def test_super_admin_can_never_submit_during_view_as(sa, client_factory, fake, settings_override):
    sup = client_factory("super")
    resp = sup.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(sa["users"]["client_user_a"].id), "reason": "QA"},
    )
    assert resp.status_code == 201, resp.text
    headers = {"X-View-As-Session": resp.json()["session_key"]}
    a = str(sa["clients"]["a"].id)
    assert sup.get("/api/v1/me", headers=headers).json()["client_services"]["merchandise"] == [a]
    cat = sup.get("/api/v1/merchandise/catalogue", headers=headers).json()
    assert cat["read_only"] is True
    assert cat["client_selection_required"] is False  # the target's scope, not the Super Administrator's
    assert [x["id"] for x in cat["eligible_clients"]] == [a]
    assert _post(sup, _body(sa["clients"]["b"].id), headers).status_code == 403
    assert sa["db"].query(MerchandiseRequest).count() == 0


def test_feature_flag_off_refuses_everyone(sa, client_factory, fake, settings_override):
    settings_override.merchandise_requests_enabled = False
    for user_key, client_key in (("super", "a"), ("client_user_a", "a")):
        c = client_factory(user_key)
        assert _post(c, _body(sa["clients"][client_key].id)).status_code == 404
        assert "merchandise" not in c.get("/api/v1/me").json()["client_services"]
    assert fake.created == []


def test_submission_needs_the_submit_permission_even_for_the_super_role():
    db = None  # never reached: the permission check short-circuits first
    perms = PermissionSet(permissions=frozenset(), roles=frozenset({ROLE_PORTAL_SUPER_ADMINISTRATOR}))
    settings = Settings(environment="test")
    assert (
        merchandise_eligible_client_ids(db, Scope(user_id=uuid.uuid4(), is_portal_admin=False), perms, settings)
        == set()
    )
    granted = PermissionSet(permissions=frozenset({PERM_MERCHANDISE_REQUESTS_SUBMIT}), roles=frozenset())
    assert (
        merchandise_eligible_client_ids(db, Scope(user_id=uuid.uuid4(), is_portal_admin=False), granted, settings)
        == set()
    )


# --------------------------------------------------------------------------- #
# Everyone else: unchanged                                                    #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("user_key", ["admin", "role_admin"])
def test_ordinary_administrator_is_unchanged(sa, client_factory, fake, settings_override, user_key):
    c = client_factory(user_key)
    assert "merchandise" not in c.get("/api/v1/me").json()["client_services"]
    assert c.get("/api/v1/merchandise/catalogue").status_code == 404
    assert _post(c, _body(sa["clients"]["a"].id)).status_code == 404
    assert fake.created == []


def test_client_user_scope_is_unchanged(sa, client_factory, fake, settings_override):
    c = client_factory("client_user_a")
    cat = c.get("/api/v1/merchandise/catalogue").json()
    assert cat["client_selection_required"] is False
    assert [x["name"] for x in cat["eligible_clients"]] == ["Acme Corp"]
    assert _post(c, _body(sa["clients"]["b"].id)).status_code == 404  # cross-client refused
    assert _post(c, _body(sa["clients"]["a"].id)).status_code == 201


def test_super_admin_reaches_admin_merchandise_surfaces(sa, client_factory, settings_override):
    c = client_factory("super")
    assert c.get("/api/v1/merchandise/my-requests").status_code == 200
    assert c.get("/api/v1/admin/merchandise-requests").status_code == 200
    assert c.get("/api/v1/admin/merchandise-catalogue/products").status_code == 200
    assert c.get("/api/v1/admin/client-documents").status_code == 200


# --------------------------------------------------------------------------- #
# Role-only administrators in admin-wide branches                             #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("user_key", ["super", "role_admin"])
def test_role_only_administrator_gets_admin_wide_data(sa, client_factory, user_key):
    c = client_factory(user_key)
    me = c.get("/api/v1/me").json()
    assert me["client_scope_kind"] == "all"
    assert me["visible_client_count"] == client_factory("admin").get("/api/v1/me").json()["visible_client_count"]
    assert me["visible_employee_count"] > 0
    staff = c.get("/api/v1/staff")
    assert staff.status_code == 200, staff.text
    assert staff.json(), "a role-only administrator must not get an empty staff list"


@pytest.mark.parametrize("user_key", ["super", "role_admin"])
def test_role_only_administrator_passes_require_portal_admin(sa, client_factory, user_key):
    # Empty body: an administrator gets past the role check to validation (422);
    # a non-administrator is refused first (403).
    assert client_factory(user_key).post("/api/v1/admin/mail-allowlist", json={}).status_code == 422
    assert client_factory("client_user_a").post("/api/v1/admin/mail-allowlist", json={}).status_code == 403


def test_administrator_applicable_content_applies_to_super_administrator():
    rule = Applicability(roles=(ROLE_PORTAL_ADMINISTRATOR,))
    settings = Settings(environment="test")
    scope = Scope(user_id=uuid.uuid4(), is_portal_admin=False, unrestricted=True)
    sup = PermissionSet(roles=frozenset({ROLE_PORTAL_SUPER_ADMINISTRATOR}))
    nobody = PermissionSet()
    assert applies(rule, scope=scope, permissions=sup, client_services={}, settings=settings)
    assert not applies(
        rule,
        scope=Scope(user_id=uuid.uuid4(), is_portal_admin=False),
        permissions=nobody,
        client_services={},
        settings=settings,
    )
    assert applies(
        Applicability(is_portal_admin=True), scope=scope, permissions=sup, client_services={}, settings=settings
    )
