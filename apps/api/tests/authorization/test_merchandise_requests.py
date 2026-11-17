"""
Merchandise requests (v2.17.0): eligibility (Client User / Client Manager on
their OWN active clients only - never Diji CS, admins, org-wide breadth or a
Business Partner), View-As refusal, idempotency + concurrency, the ambiguous
outcome (UNCERTAIN) path, reconciliation, admin resolution, the null
transport, and the management log boundary. HubSpot is always faked here.
"""

import threading
import uuid

import pytest

from app.api.v1.merchandise import get_transport
from app.core.config import Settings, get_settings
from app.integrations.hubspot.client import (
    HubSpotAmbiguousOutcome,
    HubSpotDefiniteFailure,
    NullTicketTransport,
)
from app.main import app
from app.models.audit import AuditEvent
from app.models.merchandise_request import MerchandiseRequest
from app.models.rbac import UserPermissionGrant


class FakeTransport:
    """Records every call; behaviour is scripted per test."""

    name = "hubspot"

    def __init__(self):
        self.created: list = []
        self.searches: list[str] = []
        self.create_result: object = "9001"
        self.search_result: str | None = None
        self.lock = threading.Lock()

    def create_ticket(self, draft):
        with self.lock:
            self.created.append(draft)
        if isinstance(self.create_result, Exception):
            raise self.create_result
        return self.create_result

    def find_ticket_by_reference(self, reference):
        self.searches.append(reference)
        if isinstance(self.search_result, Exception):
            raise self.search_result
        return self.search_result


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


def _body(client_id, item="gift_hamper", key=None, comment="For the team offsite"):
    return {
        "client_id": str(client_id),
        "item_key": item,
        "comment": comment,
        "idempotency_key": str(key or uuid.uuid4()),
    }


def _post(c, body, headers=None):
    return c.post("/api/v1/merchandise/requests", json=body, headers=headers or {})


# --------------------------------------------------------------------------- #
# Eligibility                                                                 #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("user_key", "client_key", "allowed"),
    [
        ("client_user_a", "a", True),
        ("manager_wide_a", "a", True),
        ("manager_team_b", "b", True),
        ("client_user_a", "b", False),  # another client
        ("diji_cs_ab", "a", False),  # internal staff never submit for a customer
        ("admin", "a", False),  # breadth is not eligibility
        ("diji_bp", "a", False),
        ("no_relationship", "a", False),
        ("revoked_client_user_a", "a", False),
    ],
)
def test_only_client_users_and_managers_of_that_client_may_submit(
    client_factory, seeded, fake, settings_override, user_key, client_key, allowed
):
    resp = _post(client_factory(user_key), _body(seeded["clients"][client_key].id))
    if allowed:
        assert resp.status_code == 201, resp.text
    else:
        assert resp.status_code == 404
        assert fake.created == []


def test_catalogue_lists_four_items_and_only_eligible_clients(client_factory, seeded, settings_override):
    body = client_factory("client_user_a").get("/api/v1/merchandise/catalogue").json()
    assert [i["label"] for i in body["items"]] == ["T-Shirt", "Gift Voucher", "Gift Hamper", "Wellness Pack"]
    assert [c["name"] for c in body["eligible_clients"]] == ["Acme Corp"]
    assert body["ticket_mode"] == "null"
    assert client_factory("diji_cs_ab").get("/api/v1/merchandise/catalogue").status_code == 404


def test_disabled_items_are_not_offered_or_accepted(client_factory, seeded, fake, settings_override):
    settings_override.merchandise_disabled_items = "gift_voucher"
    body = client_factory("client_user_a").get("/api/v1/merchandise/catalogue").json()
    assert "gift_voucher" not in [i["key"] for i in body["items"]]
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id, item="gift_voucher"))
    assert resp.status_code == 422
    assert (
        _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id, item="laptop")).status_code == 422
    )


def test_me_reports_merchandise_eligibility(client_factory, seeded, settings_override):
    a = str(seeded["clients"]["a"].id)
    assert client_factory("client_user_a").get("/api/v1/me").json()["client_services"]["merchandise"] == [a]
    services = client_factory("diji_cs_ab").get("/api/v1/me").json()["client_services"]
    assert "merchandise" not in services and "brochures" in services


def test_unauthenticated_is_rejected(client_factory, seeded, settings_override):
    assert _post(client_factory(None), _body(seeded["clients"]["a"].id)).status_code == 401


# --------------------------------------------------------------------------- #
# View-As                                                                     #
# --------------------------------------------------------------------------- #
def test_view_as_can_never_submit_or_see_the_service(client_factory, seeded, fake, settings_override):
    admin = client_factory("admin")
    resp = admin.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["client_user_a"].id), "reason": "QA"},
    )
    headers = {"X-View-As-Session": resp.json()["session_key"]}
    assert _post(admin, _body(seeded["clients"]["a"].id), headers).status_code == 403
    assert admin.get("/api/v1/merchandise/catalogue", headers=headers).status_code == 403
    me = admin.get("/api/v1/me", headers=headers).json()
    assert "merchandise" not in me["client_services"]
    assert "brochures" in me["client_services"]  # read-only preview still works
    assert fake.created == []


# --------------------------------------------------------------------------- #
# Null transport (Dev)                                                        #
# --------------------------------------------------------------------------- #
def test_null_transport_records_without_any_http_call(client_factory, seeded, settings_override, monkeypatch):
    # No fake transport: the real get_ticket_transport(settings) is used. The
    # live HubSpot transport must never even be constructed.
    from app.integrations.hubspot import client as hubspot_client

    def _forbidden(*args, **kwargs):
        raise AssertionError("HubSpotTicketTransport must not be built with HUBSPOT_TRANSPORT=null")

    monkeypatch.setattr(hubspot_client, "HubSpotTicketTransport", _forbidden)
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "RECORDED_ONLY"
    assert body["hubspot_ticket_id"] is None
    assert body["reference"].startswith("MR-")
    row = seeded["db"].query(MerchandiseRequest).one()
    assert row.status == "RECORDED_ONLY" and row.hubspot_ticket_id is None


def test_dev_wording_never_claims_a_ticket(client_factory, seeded, settings_override):
    settings_override.environment = "azure-dev"
    body = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id)).json()
    assert body["message"] == "Request recorded in DEV — HubSpot submission is disabled."


def test_settings_refuse_live_hubspot_in_dev_without_explicit_opt_in():
    with pytest.raises(ValueError):
        Settings(
            environment="azure-dev",
            hubspot_transport="hubspot",
            hubspot_access_token="x",
            hubspot_ticket_pipeline_id="1",
            hubspot_ticket_stage_id="2",
        )
    with pytest.raises(ValueError):
        # Explicitly opted in, but missing token/pipeline/stage: still refused.
        Settings(environment="test", hubspot_transport="hubspot", hubspot_allow_in_dev=True)
    ok = Settings(
        environment="test",
        hubspot_transport="hubspot",
        hubspot_allow_in_dev=True,
        hubspot_access_token="super-secret-token",
        hubspot_ticket_pipeline_id="1",
        hubspot_ticket_stage_id="2",
    )
    assert "super-secret-token" not in repr(ok)
    assert "super-secret-token" not in repr(ok.hubspot_access_token)


# --------------------------------------------------------------------------- #
# HubSpot outcomes + idempotency                                              #
# --------------------------------------------------------------------------- #
def test_success_returns_201_only_after_hubspot_confirms(client_factory, seeded, fake, settings_override):
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 201
    assert resp.json()["status"] == "SUBMITTED"
    assert resp.json()["hubspot_ticket_id"] == "9001"
    draft = fake.created[0]
    assert draft.reference in draft.subject
    assert "Gift Hamper" in draft.subject and "Acme Corp" in draft.subject
    assert "cu.a@example.com" in draft.content and "For the team offsite" in draft.content


def test_replaying_the_same_key_never_creates_a_second_ticket(client_factory, seeded, fake, settings_override):
    c = client_factory("client_user_a")
    body = _body(seeded["clients"]["a"].id)
    first = _post(c, body)
    second = _post(c, body)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert len(fake.created) == 1


def test_concurrent_submits_of_one_form_create_one_ticket(tmp_path):
    """Real concurrency: four threads, four separate sessions, one file-backed
    database. The UNIQUE key + atomic claim must yield exactly one ticket."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.db import Base
    from app.models.client import Client
    from app.models.user import User
    from app.services.merchandise import submit_request
    from app.services.merchandise_catalogue import MERCHANDISE_CATALOGUE

    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", connect_args={"timeout": 30})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as s:
        client = Client(name="Acme Corp", name_normalized="acmecorp", source_key="acme")
        user = User(entra_object_id="o", email="cu@example.com", email_normalized="cu@example.com")
        s.add_all([client, user])
        s.commit()
        client_id, user_id = client.id, user.id

    transport = FakeTransport()
    settings = Settings(environment="test")
    key = uuid.uuid4()
    item = MERCHANDISE_CATALOGUE[2]
    barrier = threading.Barrier(4)
    statuses, errors = [], []

    def go():
        with Session() as s:
            actor = s.get(User, user_id)
            client = s.get(Client, client_id)
            barrier.wait()
            try:
                out = submit_request(
                    s,
                    actor=actor,
                    client=client,
                    item=item,
                    comment=None,
                    idempotency_key=key,
                    transport=transport,
                    settings=settings,
                )
                statuses.append(out.request.status)
            except Exception as exc:  # noqa: BLE001 - collected and asserted below
                errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    engine.dispose()
    assert errors == []
    assert len(transport.created) == 1
    assert set(statuses) <= {"SUBMITTED", "PENDING"}
    with Session() as s:
        assert s.query(MerchandiseRequest).count() == 1


def test_key_reused_for_a_different_request_is_refused(client_factory, seeded, fake, settings_override):
    key = uuid.uuid4()
    assert _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id, key=key)).status_code == 201
    other_item = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id, item="t_shirt", key=key))
    assert other_item.status_code == 409
    other_user = _post(client_factory("manager_wide_a"), _body(seeded["clients"]["a"].id, key=key))
    assert other_user.status_code == 409
    assert len(fake.created) == 1


def test_definite_failure_allows_a_retry_with_the_same_key(client_factory, seeded, fake, settings_override):
    c = client_factory("client_user_a")
    body = _body(seeded["clients"]["a"].id)
    fake.create_result = HubSpotDefiniteFailure("http_400", "HubSpot rejected the request (400).")
    failed = _post(c, body)
    assert failed.status_code == 502
    assert "could not be submitted" in failed.json()["detail"]
    fake.create_result = "9002"
    retried = _post(c, body)
    assert retried.status_code == 201 and retried.json()["status"] == "SUBMITTED"
    row = seeded["db"].query(MerchandiseRequest).one()
    assert row.attempt_count == 2 and row.hubspot_ticket_id == "9002"


def test_timeout_is_uncertain_and_never_retried_automatically(client_factory, seeded, fake, settings_override):
    c = client_factory("client_user_a")
    body = _body(seeded["clients"]["a"].id)
    fake.create_result = HubSpotAmbiguousOutcome("timeout", "HubSpot did not respond in time.")
    first = _post(c, body)
    assert first.status_code == 202
    assert first.json()["status"] == "UNCERTAIN"
    assert "don't submit it again" in first.json()["message"]

    # Replays only search; a negative search keeps it UNCERTAIN - no new ticket.
    fake.create_result = "should-not-be-used"
    fake.search_result = None
    again = _post(c, body)
    assert again.status_code == 202 and again.json()["status"] == "UNCERTAIN"
    assert len(fake.created) == 1
    assert fake.searches == [first.json()["reference"]]

    # The ticket shows up in search -> SUBMITTED, still exactly one creation.
    fake.search_result = "7777"
    found = _post(c, body)
    assert found.status_code == 200 and found.json()["status"] == "SUBMITTED"
    assert found.json()["hubspot_ticket_id"] == "7777"
    assert len(fake.created) == 1


def test_unexpected_errors_are_treated_as_uncertain(client_factory, seeded, fake, settings_override):
    fake.create_result = RuntimeError("boom")
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 202 and resp.json()["status"] == "UNCERTAIN"


def test_stale_pending_becomes_uncertain_not_a_new_attempt(client_factory, seeded, fake, settings_override):
    from datetime import UTC, datetime, timedelta

    c = client_factory("client_user_a")
    key = uuid.uuid4()
    db = seeded["db"]
    db.add(
        MerchandiseRequest(
            idempotency_key=key,
            client_id=seeded["clients"]["a"].id,
            requester_user_id=seeded["users"]["client_user_a"].id,
            requester_name="CU",
            requester_email="cu.a@example.com",
            item_key="gift_hamper",
            status="PENDING",
            attempt_count=1,
            environment="test",
            last_attempt_at=datetime.now(UTC) - timedelta(minutes=10),
        )
    )
    db.commit()
    resp = _post(c, _body(seeded["clients"]["a"].id, key=key))
    assert resp.status_code == 202 and resp.json()["status"] == "UNCERTAIN"
    assert fake.created == []


def test_fresh_pending_is_reported_in_progress(client_factory, seeded, fake, settings_override):
    from datetime import UTC, datetime

    key = uuid.uuid4()
    db = seeded["db"]
    db.add(
        MerchandiseRequest(
            idempotency_key=key,
            client_id=seeded["clients"]["a"].id,
            requester_user_id=seeded["users"]["client_user_a"].id,
            requester_name="CU",
            requester_email="cu.a@example.com",
            item_key="gift_hamper",
            status="PENDING",
            attempt_count=1,
            environment="test",
            last_attempt_at=datetime.now(UTC),
        )
    )
    db.commit()
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id, key=key))
    assert resp.status_code == 409
    assert fake.created == []


def test_hourly_cap_applies_to_new_requests_only(client_factory, seeded, fake, settings_override):
    settings_override.merchandise_max_requests_per_user_per_hour = 2
    c = client_factory("client_user_a")
    first = _body(seeded["clients"]["a"].id)
    assert _post(c, first).status_code == 201
    assert _post(c, _body(seeded["clients"]["a"].id)).status_code == 201
    assert _post(c, _body(seeded["clients"]["a"].id)).status_code == 429
    assert _post(c, first).status_code == 200  # a replay is never throttled


def test_every_outcome_is_audited(client_factory, seeded, fake, settings_override):
    c = client_factory("client_user_a")
    _post(c, _body(seeded["clients"]["a"].id))
    fake.create_result = HubSpotAmbiguousOutcome("timeout", "x")
    _post(c, _body(seeded["clients"]["a"].id))
    actions = {e.action for e in seeded["db"].query(AuditEvent).all()}
    assert {"merchandise_request.submitted", "merchandise_request.uncertain"} <= actions


# --------------------------------------------------------------------------- #
# Management log + reconciliation                                             #
# --------------------------------------------------------------------------- #
def _uncertain_request(client_factory, seeded, fake):
    fake.create_result = HubSpotAmbiguousOutcome("timeout", "x")
    return _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id)).json()


@pytest.mark.parametrize("user_key", ["client_user_a", "manager_wide_a", "diji_cs_ab", "no_relationship"])
def test_log_requires_merchandise_requests_view(client_factory, seeded, settings_override, user_key):
    assert client_factory(user_key).get("/api/v1/admin/merchandise-requests").status_code == 403


def test_admin_log_lists_and_filters(client_factory, seeded, fake, settings_override):
    _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    _uncertain_request(client_factory, seeded, fake)
    admin = client_factory("admin")
    all_rows = admin.get("/api/v1/admin/merchandise-requests").json()
    assert all_rows["total"] == 2
    uncertain = admin.get("/api/v1/admin/merchandise-requests", params={"status": "UNCERTAIN"}).json()
    assert [r["status"] for r in uncertain["items"]] == ["UNCERTAIN"]
    assert uncertain["items"][0]["client_name"] == "Acme Corp"
    assert admin.get("/api/v1/admin/merchandise-requests", params={"status": "BOGUS"}).status_code == 422


def test_admin_reconcile_found_and_not_found(client_factory, seeded, fake, settings_override):
    req = _uncertain_request(client_factory, seeded, fake)
    admin = client_factory("admin")
    fake.search_result = None
    still = admin.post(f"/api/v1/admin/merchandise-requests/{req['id']}/reconcile").json()
    assert still["status"] == "UNCERTAIN" and still["reconciled_at"]
    fake.search_result = "5555"
    done = admin.post(f"/api/v1/admin/merchandise-requests/{req['id']}/reconcile").json()
    assert done["status"] == "SUBMITTED" and done["hubspot_ticket_id"] == "5555"
    assert admin.post(f"/api/v1/admin/merchandise-requests/{req['id']}/reconcile").status_code == 409


def test_admin_release_lets_the_requester_retry(client_factory, seeded, fake, settings_override):
    c = client_factory("client_user_a")
    body = _body(seeded["clients"]["a"].id)
    fake.create_result = HubSpotAmbiguousOutcome("timeout", "x")
    req = _post(c, body).json()
    admin = client_factory("admin")
    assert (
        admin.post(f"/api/v1/admin/merchandise-requests/{req['id']}/release", json={"note": "x"}).status_code
        == 422
    )
    released = admin.post(
        f"/api/v1/admin/merchandise-requests/{req['id']}/release",
        json={"note": "Checked HubSpot pipeline - no ticket exists."},
    )
    assert released.status_code == 200 and released.json()["status"] == "FAILED"
    fake.create_result = "6060"
    # client_factory swaps the app-wide auth override - re-acquire the requester.
    retried = _post(client_factory("client_user_a"), body)
    assert retried.status_code == 201 and retried.json()["hubspot_ticket_id"] == "6060"
    assert len(fake.created) == 2
    actions = {e.action for e in seeded["db"].query(AuditEvent).all()}
    assert "merchandise_request.released_for_retry" in actions


def test_admin_link_ticket(client_factory, seeded, fake, settings_override):
    req = _uncertain_request(client_factory, seeded, fake)
    admin = client_factory("admin")
    bad = admin.post(
        f"/api/v1/admin/merchandise-requests/{req['id']}/link-ticket",
        json={"hubspot_ticket_id": "abc", "note": "found it"},
    )
    assert bad.status_code == 422
    ok = admin.post(
        f"/api/v1/admin/merchandise-requests/{req['id']}/link-ticket",
        json={"hubspot_ticket_id": "4242", "note": "Found it in the pipeline"},
    )
    assert ok.status_code == 200 and ok.json()["hubspot_ticket_id"] == "4242"


def test_direct_view_grant_opens_the_log_but_not_submission(client_factory, seeded, fake, settings_override):
    db = seeded["db"]
    user = seeded["users"]["no_relationship"]
    db.add(UserPermissionGrant(user_id=user.id, permission_key="merchandise_requests.view", reason="test"))
    db.commit()
    c = client_factory("no_relationship")
    assert c.get("/api/v1/admin/merchandise-requests").status_code == 200
    assert _post(c, _body(seeded["clients"]["a"].id)).status_code == 404


def test_admin_actions_refused_during_view_as(client_factory, seeded, fake, settings_override):
    req = _uncertain_request(client_factory, seeded, fake)
    admin = client_factory("admin")
    resp = admin.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["client_user_a"].id), "reason": "QA"},
    )
    headers = {"X-View-As-Session": resp.json()["session_key"]}
    for path, body in (
        ("reconcile", None),
        ("release", {"note": "abc"}),
        ("link-ticket", {"hubspot_ticket_id": "1", "note": "abc"}),
    ):
        r = admin.post(f"/api/v1/admin/merchandise-requests/{req['id']}/{path}", json=body, headers=headers)
        assert r.status_code == 403, path


def test_null_transport_class_never_returns_a_ticket():
    assert NullTicketTransport().create_ticket(object()) is None
    assert NullTicketTransport().find_ticket_by_reference("MR-1") is None
