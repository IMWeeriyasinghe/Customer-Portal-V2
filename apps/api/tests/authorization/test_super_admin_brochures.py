"""
v2.30.0: Portal Super Administrator in customer-side Brochures & Documents.

A Super Administrator (no client relationship of their own) sees every
ACTIVE EXTERNAL client's documents plus all-clients documents, narrowed with
explicit client and audience filters - no client relationship is created.
Ordinary Portal Administrators, Client Users/Managers, Diji CS and View-As
are unchanged; View-As always shows the target's own scope, read-only.
"""

import uuid

import pytest

from app.models.assignment import UserClientAssignment
from app.models.client_document import (
    AUDIENCE_ALL_CLIENTS,
    AUDIENCE_CLIENT_SPECIFIC,
    RESOURCE_TYPE_EXTERNAL_LINK,
    ClientDocument,
)
from tests.authorization.test_super_admin_client_services import (  # noqa: F401 - fixtures
    sa,
    settings_override,
)


@pytest.fixture()
def docs(sa):  # noqa: F811
    db = sa["db"]
    uploader = sa["users"]["admin"].id
    rows = {}
    for key, client_key, audience in (
        ("a", "a", AUDIENCE_CLIENT_SPECIFIC),
        ("b", "b", AUDIENCE_CLIENT_SPECIFIC),
        ("inactive", "inactive", AUDIENCE_CLIENT_SPECIFIC),
        ("bench", "bench", AUDIENCE_CLIENT_SPECIFIC),
        ("global", None, AUDIENCE_ALL_CLIENTS),
    ):
        doc = ClientDocument(
            client_id=sa["clients"][client_key].id if client_key else None,
            title=f"Doc {key}",
            audience=audience,
            resource_type=RESOURCE_TYPE_EXTERNAL_LINK,
            external_url=f"https://example.com/{key}",
            uploaded_by_user_id=uploader,
        )
        db.add(doc)
        rows[key] = doc
    db.commit()
    sa["docs"] = rows
    return sa


def _titles(resp):
    assert resp.status_code == 200, resp.text
    return sorted(d["title"] for g in resp.json() for d in g["documents"])


def test_super_admin_sees_every_active_external_clients_documents(docs, client_factory):
    c = client_factory("super")
    assert _titles(c.get("/api/v1/client-documents")) == ["Doc a", "Doc b", "Doc global"]
    ext = sorted(str(docs["clients"][k].id) for k in ("a", "b", "c"))
    assert sorted(c.get("/api/v1/me").json()["client_services"]["brochures"]) == ext
    filters = c.get("/api/v1/client-documents/filters").json()
    assert filters["global_view"] is True
    assert sorted(x["id"] for x in filters["clients"]) == ext
    # no artificial relationship was created
    assert docs["db"].query(UserClientAssignment).filter_by(user_id=docs["users"]["super"].id).count() == 0


def test_super_admin_client_and_audience_filters(docs, client_factory):
    c = client_factory("super")
    b = docs["clients"]["b"].id
    assert _titles(c.get(f"/api/v1/client-documents?client_id={b}")) == ["Doc b", "Doc global"]
    assert _titles(c.get(f"/api/v1/client-documents?client_id={b}&audience=client_specific")) == ["Doc b"]
    assert _titles(c.get("/api/v1/client-documents?audience=all_clients")) == ["Doc global"]
    assert _titles(c.get("/api/v1/client-documents?audience=client_specific")) == ["Doc a", "Doc b"]
    assert c.get("/api/v1/client-documents?audience=everyone").status_code == 422


@pytest.mark.parametrize("client_key", ["inactive", "bench", "review", None])
def test_super_admin_cannot_filter_to_an_ineligible_client(docs, client_factory, client_key):
    client_id = docs["clients"][client_key].id if client_key else uuid.uuid4()
    assert client_factory("super").get(f"/api/v1/client-documents?client_id={client_id}").status_code == 404


@pytest.mark.parametrize("user_key", ["admin", "role_admin"])
def test_ordinary_administrator_is_unchanged(docs, client_factory, user_key):
    c = client_factory(user_key)
    assert _titles(c.get("/api/v1/client-documents")) == ["Doc global"]
    assert c.get(f"/api/v1/client-documents?client_id={docs['clients']['a'].id}").status_code == 404
    assert c.get("/api/v1/client-documents/filters").json() == {"global_view": False, "clients": []}
    assert "brochures" not in c.get("/api/v1/me").json()["client_services"]


def test_client_user_audience_restrictions_are_unchanged(docs, client_factory):
    c = client_factory("client_user_a")
    assert _titles(c.get("/api/v1/client-documents")) == ["Doc a", "Doc global"]
    assert c.get(f"/api/v1/client-documents?client_id={docs['clients']['b'].id}").status_code == 404
    assert _titles(c.get("/api/v1/client-documents?audience=client_specific")) == ["Doc a"]
    filters = c.get("/api/v1/client-documents/filters").json()
    assert filters["global_view"] is False
    assert [x["name"] for x in filters["clients"]] == ["Acme Corp"]


def test_view_as_uses_the_target_scope(docs, client_factory):
    sup = client_factory("super")
    resp = sup.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(docs["users"]["client_user_a"].id), "reason": "QA"},
    )
    assert resp.status_code == 201, resp.text
    headers = {"X-View-As-Session": resp.json()["session_key"]}
    assert _titles(sup.get("/api/v1/client-documents", headers=headers)) == ["Doc a", "Doc global"]
    filters = sup.get("/api/v1/client-documents/filters", headers=headers).json()
    assert filters["global_view"] is False
    me = sup.get("/api/v1/me", headers=headers).json()
    assert me["client_services_read_only"] is True
    assert me["client_services"]["brochures"] == [str(docs["clients"]["a"].id)]
    # management writes stay refused while View-As is active
    assert sup.delete(f"/api/v1/admin/client-documents/{docs['docs']['a'].id}", headers=headers).status_code == 403


def test_feature_flag_off_hides_brochures_for_the_super_admin(docs, client_factory, settings_override):  # noqa: F811
    settings_override.client_documents_enabled = False
    c = client_factory("super")
    assert c.get("/api/v1/client-documents").status_code == 404
    assert "brochures" not in c.get("/api/v1/me").json()["client_services"]


@pytest.mark.parametrize(
    ("roles", "permissions", "internal"),
    [
        (frozenset({"portal_super_administrator"}), frozenset(), True),
        (frozenset(), frozenset({"leave.approve_all"}), True),
        (frozenset({"portal_administrator"}), frozenset(), False),
        (frozenset(), frozenset(), False),
    ],
)
def test_leave_provenance_viewer_internal_only_for_effective_super_administrator(roles, permissions, internal):
    """v2.30.0: internal provenance detail (approver email/role, last-modifier
    identity) follows the EFFECTIVE Super Administrator role or
    leave.approve_all, never the legacy users.is_portal_admin column, so an
    ordinary Portal Administrator (legacy flag or role) is not internal."""
    from app.api.v1.leave import _viewer
    from app.models.rbac import PERM_LEAVE_APPROVE_ALL, ROLE_PORTAL_SUPER_ADMINISTRATOR
    from app.services.permissions import PermissionSet
    from app.services.scope import Scope

    assert ROLE_PORTAL_SUPER_ADMINISTRATOR == "portal_super_administrator"
    assert PERM_LEAVE_APPROVE_ALL == "leave.approve_all"
    scope = Scope(user_id=uuid.uuid4(), is_portal_admin=True, unrestricted=True)
    assert _viewer(scope, PermissionSet(permissions=permissions, roles=roles)).internal is internal
