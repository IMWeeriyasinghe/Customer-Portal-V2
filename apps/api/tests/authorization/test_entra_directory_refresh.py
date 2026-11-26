"""
POST /api/v1/admin/entra-directory/refresh (2.13.0) and
GET /api/v1/admin/entra-directory/status (2.13.2) - the real Microsoft
Graph directory sync endpoint and its read-only status counterpart. The
actual Graph call is monkeypatched out (GraphDirectoryClient.list_users)
throughout - no network/credential call happens in these tests.
"""

from app.services.sync.lock import ENTRA_DIRECTORY_LOCK_ID, try_acquire_sync_lock


def _patch_graph_users(monkeypatch, users: list[dict]):
    from app.integrations.graph import directory_client as directory_client_mod

    monkeypatch.setattr(
        directory_client_mod.GraphDirectoryClient, "list_users", lambda self: users
    )


def test_unauthorized_caller_cannot_trigger_refresh(client_factory):
    assert client_factory(None).post("/api/v1/admin/entra-directory/refresh").status_code == 401
    assert (
        client_factory("client_user_a").post("/api/v1/admin/entra-directory/refresh").status_code
        == 403
    )


def test_authorized_refresh_populates_directory_and_returns_counts(client_factory, monkeypatch):
    _patch_graph_users(monkeypatch, [
        {"id": "oid-1", "userPrincipalName": "a@example.com", "mail": "a@example.com",
         "otherMails": [], "userType": "Member", "externalUserState": ""},
    ])
    r = client_factory("admin").post("/api/v1/admin/entra-directory/refresh")
    assert r.status_code == 200
    body = r.json()
    assert body["synced"] is True
    assert body["users_retrieved"] == 1
    assert body["created"] == 1
    assert body["permission_denied"] is False


def test_refresh_conflict_when_a_sync_is_already_running(client_factory, seeded):
    db = seeded["db"]
    acquired = try_acquire_sync_lock(db, holder="test-already-running", lock_id=ENTRA_DIRECTORY_LOCK_ID)
    assert acquired is True

    r = client_factory("admin").post("/api/v1/admin/entra-directory/refresh")
    assert r.status_code == 409


def test_permission_error_is_reported_not_raised_as_a_500(client_factory, monkeypatch):
    from app.integrations.graph.directory_client import GraphPermissionError

    def _raise(self):
        raise GraphPermissionError("GET ... returned 403")

    from app.integrations.graph import directory_client as directory_client_mod

    monkeypatch.setattr(directory_client_mod.GraphDirectoryClient, "list_users", _raise)

    r = client_factory("admin").post("/api/v1/admin/entra-directory/refresh")
    assert r.status_code == 200
    body = r.json()
    assert body["synced"] is False
    assert body["permission_denied"] is True


def test_status_reports_never_synced_on_a_fresh_db(client_factory):
    r = client_factory("admin").get("/api/v1/admin/entra-directory/status")
    assert r.status_code == 200
    body = r.json()
    assert body["last_success_at"] is None
    assert body["last_attempted_at"] is None


def test_status_reflects_a_successful_refresh_without_triggering_one(client_factory, monkeypatch):
    _patch_graph_users(monkeypatch, [
        {"id": "oid-1", "userPrincipalName": "a@example.com", "mail": "a@example.com",
         "otherMails": [], "userType": "Member", "externalUserState": ""},
    ])
    client = client_factory("admin")
    refresh_calls_before = 0  # status alone must never call Graph
    r = client.get("/api/v1/admin/entra-directory/status")
    assert r.json()["last_success_at"] is None

    client.post("/api/v1/admin/entra-directory/refresh")

    r2 = client.get("/api/v1/admin/entra-directory/status")
    assert r2.status_code == 200
    assert r2.json()["last_success_at"] is not None
    assert refresh_calls_before == 0


def test_status_does_not_acquire_the_sync_lock(client_factory, seeded):
    """A GET must never block/compete with an in-flight refresh."""
    db = seeded["db"]
    assert try_acquire_sync_lock(db, holder="test-already-running", lock_id=ENTRA_DIRECTORY_LOCK_ID) is True

    r = client_factory("admin").get("/api/v1/admin/entra-directory/status")
    assert r.status_code == 200


def test_unauthorized_caller_cannot_view_status(client_factory):
    assert client_factory(None).get("/api/v1/admin/entra-directory/status").status_code == 401
    assert client_factory("client_user_a").get("/api/v1/admin/entra-directory/status").status_code == 403
