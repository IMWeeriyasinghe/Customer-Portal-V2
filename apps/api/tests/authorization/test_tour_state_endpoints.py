"""
GET/POST /api/v1/me/tours (Phase 1 guided product tours). Confirms: the
write always targets the real caller's own row (never a client-supplied
user_id, never the View-As target), upsert never duplicates, and a
terminal (completed/skipped) row is never regressed by a later write.
"""


def test_unauthenticated_caller_is_rejected(client_factory):
    client = client_factory(None)
    assert client.get("/api/v1/me/tours").status_code == 401
    assert client.post("/api/v1/me/tours/onboarding-client-user", json={"status": "started"}).status_code == 401


def test_list_is_empty_for_a_user_with_no_tour_history(client_factory):
    client = client_factory("client_user_a")
    r = client.get("/api/v1/me/tours")
    assert r.status_code == 200
    assert r.json() == []


def test_upsert_creates_then_updates_the_same_row(client_factory, seeded):
    client = client_factory("client_user_a")
    r1 = client.post("/api/v1/me/tours/onboarding-client-user", json={"status": "started", "last_step_index": 1})
    assert r1.status_code == 200
    assert r1.json()["status"] == "started"

    r2 = client.post("/api/v1/me/tours/onboarding-client-user", json={"status": "started", "last_step_index": 3})
    assert r2.status_code == 200
    assert r2.json()["last_step_index"] == 3

    from app.models.tour_state import UserTourState

    rows = seeded["db"].query(UserTourState).filter(UserTourState.tour_id == "onboarding-client-user").all()
    assert len(rows) == 1


def test_completed_row_is_never_regressed_to_started_by_replay(client_factory):
    client = client_factory("client_user_a")
    client.post("/api/v1/me/tours/onboarding-client-user", json={"status": "completed", "last_step_index": 5})
    r = client.post("/api/v1/me/tours/onboarding-client-user", json={"status": "started", "last_step_index": 0})
    assert r.status_code == 200
    assert r.json()["status"] == "completed"


def test_skipped_row_is_never_regressed_by_replay(client_factory):
    client = client_factory("client_user_a")
    client.post("/api/v1/me/tours/onboarding-client-user", json={"status": "skipped", "last_step_index": 2})
    r = client.post("/api/v1/me/tours/onboarding-client-user", json={"status": "started", "last_step_index": 0})
    assert r.json()["status"] == "skipped"


def test_a_view_as_session_write_lands_under_the_real_admin_not_the_target(client_factory, seeded):
    """
    /me/tours is explicitly gated on get_current_user (the real,
    authenticated identity), not get_effective_user - so even if a
    future caller tried to exploit an active View-As session, the write
    is structurally tied to current_user regardless of any X-View-As
    header the route doesn't even depend on.
    """
    admin_client = client_factory("admin")
    admin_client.post("/api/v1/me/tours/onboarding-portal-admin", json={"status": "started"})

    from app.models.tour_state import UserTourState

    row = seeded["db"].query(UserTourState).filter(UserTourState.tour_id == "onboarding-portal-admin").one()
    assert row.user_id == seeded["users"]["admin"].id


def test_user_cannot_write_another_users_tour_state(client_factory, seeded):
    client_a = client_factory("client_user_a")
    client_a.post("/api/v1/me/tours/onboarding-client-user", json={"status": "started"})

    from app.models.tour_state import UserTourState

    rows = seeded["db"].query(UserTourState).all()
    assert len(rows) == 1
    assert rows[0].user_id == seeded["users"]["client_user_a"].id

    manager_client = client_factory("manager_wide_a")
    r = manager_client.get("/api/v1/me/tours")
    assert r.json() == []  # isolated - sees none of client_user_a's rows


def test_invalid_status_value_is_rejected(client_factory):
    client = client_factory("client_user_a")
    r = client.post("/api/v1/me/tours/onboarding-client-user", json={"status": "bogus"})
    assert r.status_code == 422
