"""
Tests for the Team Assignments client-loading + mandatory-Client fix:

- GET /admin/clients/lookup: a restricted, active-only client projection
  reachable by team_assignments.manage OR access.manage (unlike the full
  GET /admin/clients, which stays access.manage-only).
- Preassignment CRUD (list/create/patch) reachable by team_assignments.manage
  alone, not just access.manage - a "Team Assignments only" persona (no
  Access & Relationships) can manage pre-assignments end to end.
- CLIENT_USER/CLIENT_MANAGER pre-assignments now require a valid, active
  client at creation; DIJI_CS keeps its existing optional behaviour.
"""
import pytest

from app.models.client import Client
from app.models.rbac import UserPermissionGrant


@pytest.fixture()
def team_only(seeded):
    """
    Grants team_assignments.manage directly to the baseline no-relationship
    seeded user, and nothing else - no access.manage, no assignable role.
    UserPermissionGrant has no FK to `permissions`, so this needs no RBAC
    catalogue seed (see the model's own docstring).
    """
    db = seeded["db"]
    user = seeded["users"]["no_relationship"]
    db.add(UserPermissionGrant(user_id=user.id, permission_key="team_assignments.manage", reason="test"))
    db.commit()
    return "no_relationship"


@pytest.fixture()
def inactive_client(seeded):
    db = seeded["db"]
    client = Client(name="Dormant Co", name_normalized="dormantco", source_key="dormant", is_active=False)
    db.add(client)
    db.commit()
    return client


# --------------------------------------------------------------------------- #
# GET /admin/clients/lookup                                                   #
# --------------------------------------------------------------------------- #


def test_client_lookup_returns_minimal_active_only_fields(client_factory, seeded, inactive_client):
    resp = client_factory("admin").get("/api/v1/admin/clients/lookup")
    assert resp.status_code == 200
    rows = resp.json()
    assert rows, "conftest seeds active clients a/b/c"
    for row in rows:
        assert set(row.keys()) == {"id", "name", "is_active"}
        assert row["is_active"] is True
    assert inactive_client.name not in {row["name"] for row in rows}


def test_client_lookup_reachable_by_team_assignments_manage_alone(client_factory, team_only):
    resp = client_factory(team_only).get("/api/v1/admin/clients/lookup")
    assert resp.status_code == 200
    assert resp.json()


def test_client_lookup_requires_a_permission(client_factory):
    resp = client_factory("client_user_a").get("/api/v1/admin/clients/lookup")
    assert resp.status_code == 403


def test_full_clients_endpoint_stays_access_manage_only(client_factory, team_only):
    """The restricted lookup must not accidentally widen the full admin
    clients endpoint - a Team Assignments-only persona still cannot reach
    the admin-only fields (classification/is_internal_bench)."""
    resp = client_factory(team_only).get("/api/v1/admin/clients")
    assert resp.status_code == 403


# --------------------------------------------------------------------------- #
# Preassignment CRUD reachable by team_assignments.manage alone               #
# --------------------------------------------------------------------------- #


def test_team_assignments_manage_alone_can_list_create_patch_preassignments(client_factory, seeded, team_only):
    c = client_factory(team_only)
    client_a = seeded["clients"]["a"]

    created = c.post(
        "/api/v1/admin/preassignments",
        json={
            "email": "carla.candidate@example.com",
            "intended_role": "CLIENT_USER",
            "client_id_hint": str(client_a.id),
        },
    )
    assert created.status_code == 201, created.text
    preassignment_id = created.json()["id"]

    listed = c.get("/api/v1/admin/preassignments")
    assert listed.status_code == 200
    assert any(p["id"] == preassignment_id for p in listed.json())

    approved = c.patch(f"/api/v1/admin/preassignments/{preassignment_id}", json={"status": "APPROVED"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"


def test_preassignment_endpoints_403_without_either_permission(client_factory):
    c = client_factory("client_user_a")
    assert c.get("/api/v1/admin/preassignments").status_code == 403
    assert (
        c.post(
            "/api/v1/admin/preassignments", json={"email": "x@example.com", "intended_role": "CLIENT_USER"}
        ).status_code
        == 403
    )


# --------------------------------------------------------------------------- #
# Mandatory, validated Client for CLIENT_USER / CLIENT_MANAGER                #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("role", ["CLIENT_USER", "CLIENT_MANAGER"])
def test_client_mandatory_role_requires_a_client(client_factory, role):
    resp = client_factory("admin").post(
        "/api/v1/admin/preassignments", json={"email": f"needs.client.{role}@example.com", "intended_role": role}
    )
    assert resp.status_code == 400
    assert "client is required" in resp.json()["detail"].lower()


@pytest.mark.parametrize("role", ["CLIENT_USER", "CLIENT_MANAGER"])
def test_client_mandatory_role_rejects_inactive_client(client_factory, role, inactive_client):
    resp = client_factory("admin").post(
        "/api/v1/admin/preassignments",
        json={
            "email": f"bad.client.{role}@example.com",
            "intended_role": role,
            "client_id_hint": str(inactive_client.id),
        },
    )
    assert resp.status_code == 400
    assert "valid, active client" in resp.json()["detail"].lower()


@pytest.mark.parametrize("role", ["CLIENT_USER", "CLIENT_MANAGER"])
def test_client_mandatory_role_accepts_a_valid_active_client(client_factory, seeded, role):
    client_a = seeded["clients"]["a"]
    payload = {
        "email": f"good.client.{role}@example.com",
        "intended_role": role,
        "client_id_hint": str(client_a.id),
    }
    if role == "CLIENT_MANAGER":
        # A Client Manager pre-assignment requires an explicit, deliberate
        # access-scope choice (v2.6.0 Team-Scoped Client Manager
        # Pre-assignments) - it is never silently defaulted to Client-wide.
        payload["manager_scope"] = "CLIENT_WIDE"
    resp = client_factory("admin").post("/api/v1/admin/preassignments", json=payload)
    assert resp.status_code == 201, resp.text


def test_diji_cs_client_stays_optional(client_factory):
    """No regression: DIJI_CS is not in the mandatory-client set."""
    resp = client_factory("admin").post(
        "/api/v1/admin/preassignments", json={"email": "cs.optional@example.com", "intended_role": "DIJI_CS"}
    )
    assert resp.status_code == 201, resp.text
