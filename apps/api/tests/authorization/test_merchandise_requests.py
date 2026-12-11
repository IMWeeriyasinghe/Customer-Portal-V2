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

from app.api.v1.merchandise import get_hubspot_checker, get_transport
from app.core.config import Settings, get_settings
from app.integrations.hubspot.client import (
    LINK_LINKED,
    LINK_NO_CONTACT,
    LINK_NO_MATCH,
    HubSpotAmbiguousOutcome,
    HubSpotDefiniteFailure,
    LinkResult,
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


def test_catalogue_lists_standard_items_plus_custom_and_only_eligible_clients(
    client_factory, seeded, settings_override
):
    body = client_factory("client_user_a").get("/api/v1/merchandise/catalogue").json()
    assert [i["key"] for i in body["items"]] == [
        "branded_merchandise",
        "gift_voucher",
        "gift_hamper",
        "wellness_pack",
        "other",
    ]
    assert [i["label"] for i in body["items"]][-1] == "Other / Custom Request"
    assert [c["name"] for c in body["eligible_clients"]] == ["Acme Corp"]
    assert body["ticket_mode"] == "null"
    assert body["read_only"] is False
    # v2.25.0: DIJI_CS users see the catalogue in read-only mode (200), not 404
    diji_cs_body = client_factory("diji_cs_ab").get("/api/v1/merchandise/catalogue").json()
    assert diji_cs_body["read_only"] is True
    assert diji_cs_body["eligible_clients"] == []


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
def test_view_as_shows_the_service_read_only_but_can_never_submit(client_factory, seeded, fake, settings_override):
    admin = client_factory("admin")
    resp = admin.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["client_user_a"].id), "reason": "QA"},
    )
    headers = {"X-View-As-Session": resp.json()["session_key"]}
    a = str(seeded["clients"]["a"].id)
    me = admin.get("/api/v1/me", headers=headers).json()
    assert me["client_services"]["merchandise"] == [a]  # same navigation as the customer
    assert me["client_services"]["brochures"] == [a]
    assert me["client_services_read_only"] is True
    catalogue = admin.get("/api/v1/merchandise/catalogue", headers=headers)
    assert catalogue.status_code == 200
    assert catalogue.json()["read_only"] is True
    assert [c["id"] for c in catalogue.json()["eligible_clients"]] == [a]
    assert _post(admin, _body(seeded["clients"]["a"].id), headers).status_code == 403
    assert _post(admin, _custom_body(seeded["clients"]["a"].id), headers).status_code == 403
    assert seeded["db"].query(MerchandiseRequest).count() == 0
    assert fake.created == []
    # Without View-As the admin (no relationship) still has no merchandise.
    plain = admin.get("/api/v1/me")
    assert plain.status_code == 200, plain.text
    assert plain.json()["client_services_read_only"] is False
    assert "merchandise" not in admin.get("/api/v1/me").json()["client_services"]


def test_prospective_preview_shows_client_services_for_a_future_client_user(
    client_factory, seeded, settings_override
):
    """v2.17.2 root cause: a PROSPECTIVE preview (never-signed-in Client
    User/Manager) had an EMPTY permission set, so Client Services vanished.
    It now gets the baseline keys the person will hold on first sign-in."""
    from app.models.assignment import CLIENT_USER
    from app.models.preassignment import STATUS_APPROVED, PortalPreassignment

    db = seeded["db"]
    db.add(
        PortalPreassignment(
            email="future.user@example.com",
            email_normalized="future.user@example.com",
            intended_role=CLIENT_USER,
            client_id_hint=str(seeded["clients"]["a"].id),
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()
    admin = client_factory("admin")
    resp = admin.post("/api/v1/admin/view-as", json={"target_email": "future.user@example.com", "reason": "QA"})
    assert resp.status_code == 201, resp.text
    headers = {"X-View-As-Session": resp.json()["session_key"]}
    a = str(seeded["clients"]["a"].id)
    me = admin.get("/api/v1/me", headers=headers).json()
    assert me["permissions"] == []  # general capabilities are still not granted to a preview
    assert me["client_services"] == {"brochures": [a], "merchandise": [a]}
    assert me["client_services_read_only"] is True
    assert admin.get("/api/v1/client-documents", headers=headers).status_code == 200
    assert admin.get("/api/v1/merchandise/catalogue", headers=headers).json()["read_only"] is True
    assert _post(admin, _body(seeded["clients"]["a"].id), headers).status_code == 403


# --------------------------------------------------------------------------- #
# Quantity and Other / Custom Request (v2.17.2)                               #
# --------------------------------------------------------------------------- #
def _custom_body(client_id, name="Branded umbrellas", details="Twenty navy umbrellas with our logo", **extra):
    body = _body(client_id, item="other", comment=details)
    body["custom_item_name"] = name
    body.update(extra)
    return body


def test_standard_request_records_quantity(client_factory, seeded, fake, settings_override):
    body = _body(seeded["clients"]["a"].id, item="wellness_pack", comment="Sizes: 3x M, 2x L, navy")
    body["quantity"] = 5
    resp = _post(client_factory("client_user_a"), body)
    assert resp.status_code == 201, resp.text
    assert resp.json()["quantity"] == 5 and resp.json()["custom_item_name"] is None
    row = seeded["db"].query(MerchandiseRequest).one()
    assert row.quantity == 5 and row.comment == "Sizes: 3x M, 2x L, navy"
    draft = fake.created[0]
    # v2.25.0 format: padded fields ("Quantity:     5") and Client name (not ID)
    assert "Quantity:     5" in draft.content and "Sizes: 3x M" in draft.content
    assert "Acme Corp" in draft.content


def test_quantity_defaults_to_one_and_must_be_a_positive_whole_number(
    client_factory, seeded, fake, settings_override
):
    c = client_factory("client_user_a")
    a = seeded["clients"]["a"].id
    assert _post(c, _body(a)).json()["quantity"] == 1
    for bad in (0, -1, 1.5, "two", 1001):
        body = _body(a)
        body["quantity"] = bad
        assert _post(c, body).status_code == 422, bad


def test_custom_request_is_recorded_with_name_and_description(client_factory, seeded, fake, settings_override):
    resp = _post(client_factory("client_user_a"), _custom_body(seeded["clients"]["a"].id, quantity=20))
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["item_key"] == "other" and out["item_label"] == "Other / Custom Request"
    assert out["custom_item_name"] == "Branded umbrellas" and out["quantity"] == 20
    draft = fake.created[0]
    # v2.25.0 subject: "Merchandise Request - {ref} - {custom_item_name} ({client})"
    assert "Merchandise Request" in draft.subject and "Branded umbrellas" in draft.subject
    assert "Item name:" in draft.content and "Branded umbrellas" in draft.content
    assert "Quantity:     20" in draft.content and "Twenty navy umbrellas" in draft.content
    log = client_factory("admin").get("/api/v1/admin/merchandise-requests").json()["items"][0]
    assert log["custom_item_name"] == "Branded umbrellas" and log["quantity"] == 20


@pytest.mark.parametrize(
    ("name", "details"),
    [
        (None, "Twenty navy umbrellas"),
        ("  ", "Twenty navy umbrellas"),
        ("Umbrellas", None),
        ("Umbrellas", "short"),
    ],
)
def test_custom_request_requires_a_name_and_a_meaningful_description(
    client_factory, seeded, fake, settings_override, name, details
):
    resp = _post(
        client_factory("client_user_a"), _custom_body(seeded["clients"]["a"].id, name=name, details=details)
    )
    assert resp.status_code == 422
    assert fake.created == []


def test_custom_item_name_is_refused_for_standard_items(client_factory, seeded, fake, settings_override):
    body = _body(seeded["clients"]["a"].id)
    body["custom_item_name"] = "Something"
    assert _post(client_factory("client_user_a"), body).status_code == 422


def test_replaying_a_key_with_a_different_quantity_is_a_conflict(client_factory, seeded, fake, settings_override):
    c = client_factory("client_user_a")
    key = uuid.uuid4()
    first = _body(seeded["clients"]["a"].id, key=key)
    assert _post(c, first).status_code == 201
    assert _post(c, first).status_code == 200  # identical replay -> original outcome
    changed = dict(first, quantity=3)
    assert _post(c, changed).status_code == 409
    assert len(fake.created) == 1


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
        hubspot_test_tickets=True,
        hubspot_live_requesters="tester@example.com",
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


# --------------------------------------------------------------------------- #
# v2.20.1 ticket format + test-ticket marking                                 #
# --------------------------------------------------------------------------- #
def test_ticket_subject_and_sections_follow_the_agreed_format(client_factory, seeded, fake, settings_override):
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 201
    draft = fake.created[0]
    ref = resp.json()["reference"]
    # v2.25.0 format: "Merchandise Request - {ref} - {item} ({client})"
    assert draft.subject == f"Merchandise Request – {ref} – Gift Hamper (Acme Corp)"  # noqa: RUF001
    assert not draft.subject.startswith("[TEST")
    lines = draft.content.splitlines()
    for heading in ("REQUEST DETAILS", "ORDER"):
        assert heading in lines, heading
    assert "Acme Corp" in draft.content
    actor = seeded["users"]["client_user_a"]
    assert actor.email in draft.content
    assert "Integration validation only" not in draft.content


def test_test_ticket_mode_prefixes_subject_and_adds_banner(client_factory, seeded, fake, settings_override):
    settings_override.hubspot_test_tickets = True
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 201
    draft = fake.created[0]
    # v2.25.0 test-ticket format
    assert draft.subject.startswith("[TEST - CUSTOMER PORTAL V2] Merchandise Request –")  # noqa: RUF001
    assert draft.content.splitlines()[0] == "Integration validation only - not a real customer request."
    assert len(fake.created) == 1


@pytest.mark.parametrize("environment", ["test", "dev"])
def test_live_transport_outside_prod_requires_test_ticket_marking(environment):
    live = dict(
        environment=environment,
        hubspot_transport="hubspot",
        hubspot_allow_in_dev=True,
        hubspot_access_token="t",
        hubspot_ticket_pipeline_id="1",
        hubspot_ticket_stage_id="2",
    )
    with pytest.raises(ValueError, match="HUBSPOT_TEST_TICKETS"):
        Settings(**live)
    marked = Settings(**live, hubspot_test_tickets=True, hubspot_live_requesters="tester@example.com")
    assert marked.hubspot_test_tickets is True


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
    other_item = _post(
        client_factory("client_user_a"), _body(seeded["clients"]["a"].id, item="wellness_pack", key=key)
    )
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


# --------------------------------------------------------------------------- #
# Category-specific details (v2.19.0)                                         #
# --------------------------------------------------------------------------- #
def _details_body(client_id, item, details, **extra):
    body = _body(client_id, item=item, comment="Please deliver to reception")
    body["details"] = details
    body.update(extra)
    return body


def test_catalogue_lists_the_detail_fields_for_each_category(client_factory, seeded, settings_override):
    items = {
        i["key"]: i["detail_fields"]
        for i in client_factory("client_user_a").get("/api/v1/merchandise/catalogue").json()["items"]
    }
    assert items == {
        "branded_merchandise": [],
        "gift_voucher": ["value", "message", "delivery_date"],
        "gift_hamper": ["value", "message", "delivery_date"],
        "wellness_pack": [],
        "other": [],
    }


def test_tshirt_is_no_longer_offered_for_new_requests(client_factory, seeded, fake, settings_override):
    details = {"size": "M", "colour": "Navy", "design": "Front logo, white"}
    resp = _post(client_factory("client_user_a"), _details_body(seeded["clients"]["a"].id, "t_shirt", details))
    assert resp.status_code == 422
    assert fake.created == [] and seeded["db"].query(MerchandiseRequest).count() == 0


def test_historic_tshirt_requests_stay_readable_exactly_as_recorded(
    client_factory, seeded, fake, settings_override
):
    """A pre-2.20.0 T-Shirt request keeps its key, label and details - it is
    never re-mapped to a catalogue product."""
    db = seeded["db"]
    requester = seeded["users"]["client_user_a"]
    details = {"size": "M", "colour": "Navy", "design": "Front logo, white"}
    row = MerchandiseRequest(
        idempotency_key=uuid.uuid4(),
        client_id=seeded["clients"]["a"].id,
        requester_user_id=requester.id,
        requester_name="Historic Requester",
        requester_email="historic@example.com",
        item_key="t_shirt",
        quantity=4,
        details=details,
        status="RECORDED_ONLY",
        attempt_count=1,
        environment="test",
    )
    db.add(row)
    db.commit()
    log = client_factory("admin").get("/api/v1/admin/merchandise-requests").json()["items"][0]
    assert log["item_key"] == "t_shirt" and log["item_label"] == "T-Shirt"
    assert log["details"] == details and log["quantity"] == 4
    assert log["product_id"] is None and log["product_snapshot"] is None


def test_voucher_details_are_normalised(client_factory, seeded, fake, settings_override):
    from datetime import UTC, datetime, timedelta

    when = (datetime.now(UTC).date() + timedelta(days=10)).isoformat()
    resp = _post(
        client_factory("client_user_a"),
        _details_body(
            seeded["clients"]["a"].id,
            "gift_voucher",
            {"value": 50, "message": "Thank you!", "delivery_date": when},
        ),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["details"] == {"value": "50.00", "message": "Thank you!", "delivery_date": when}
    assert "Value (AUD): 50.00" in fake.created[0].content


@pytest.mark.parametrize(
    ("item", "details"),
    [
        ("wellness_pack", {"size": "M"}),  # not agreed for this category
        ("gift_voucher", {"colour": "Red"}),
        ("branded_merchandise", {"size": "M"}),  # options come from the variant
        ("other", {"message": "hi"}),
        ("gift_voucher", {"logo_url": "https://evil.example/x.png"}),  # unknown key: never stored
        ("gift_hamper", {"value": 0}),
        ("gift_hamper", {"value": -5}),
        ("gift_hamper", {"delivery_date": "2001-01-01"}),
        ("gift_voucher", {"message": "x" * 501}),
    ],
)
def test_unrelated_or_invalid_details_are_rejected(client_factory, seeded, fake, settings_override, item, details):
    body = _details_body(seeded["clients"]["a"].id, item, details)
    if item == "other":
        body["custom_item_name"] = "Umbrellas"
        body["comment"] = "Twenty navy umbrellas"
    assert _post(client_factory("client_user_a"), body).status_code == 422
    assert fake.created == []
    assert seeded["db"].query(MerchandiseRequest).count() == 0


def test_blank_details_are_dropped_and_details_stay_optional(client_factory, seeded, fake, settings_override):
    resp = _post(
        client_factory("client_user_a"),
        _details_body(seeded["clients"]["a"].id, "gift_voucher", {"message": "  "}),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["details"] == {}
    assert seeded["db"].query(MerchandiseRequest).one().details is None


def test_existing_rows_without_details_still_serialise(client_factory, seeded, fake, settings_override):
    assert _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id)).status_code == 201
    row = seeded["db"].query(MerchandiseRequest).one()
    row.details = None
    seeded["db"].commit()
    log = client_factory("admin").get("/api/v1/admin/merchandise-requests").json()["items"][0]
    assert log["details"] == {} and log["quantity"] == 1


def test_view_as_post_with_details_is_rejected_and_nothing_persists(
    client_factory, seeded, fake, settings_override
):
    admin = client_factory("admin")
    key = admin.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["client_user_a"].id), "reason": "QA"},
    ).json()["session_key"]
    body = _details_body(seeded["clients"]["a"].id, "gift_voucher", {"message": "Thanks"})
    assert _post(admin, body, {"X-View-As-Session": key}).status_code == 403
    assert seeded["db"].query(MerchandiseRequest).count() == 0
    assert fake.created == []


def test_admin_form_preview_is_read_only_and_lists_no_clients(client_factory, seeded, fake, settings_override):
    resp = client_factory("admin").get("/api/v1/admin/merchandise-requests/form-preview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["read_only"] is True and body["eligible_clients"] == []
    assert len(body["items"]) == 5
    # Customers (no merchandise_requests.view) cannot use the Management preview.
    assert (
        client_factory("client_user_a").get("/api/v1/admin/merchandise-requests/form-preview").status_code == 403
    )
    # An admin with no relationship still cannot submit.
    assert _post(client_factory("admin"), _body(seeded["clients"]["a"].id)).status_code == 404
    assert seeded["db"].query(MerchandiseRequest).count() == 0


# --------------------------------------------------------------------------- #
# v2.21.0 HubSpot Contact/Company linking (after creation, best-effort)       #
# --------------------------------------------------------------------------- #
class LinkingFake(FakeTransport):
    def __init__(self):
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self.link_result: object = LinkResult(
            contact=LINK_LINKED, company=LINK_LINKED, contact_id="501", company_id="701"
        )

    def link_records(self, ticket_id, requester_email):
        self.links.append((ticket_id, requester_email))
        if isinstance(self.link_result, Exception):
            raise self.link_result
        return self.link_result


@pytest.fixture()
def linking_fake():
    transport = LinkingFake()
    app.dependency_overrides[get_transport] = lambda: transport
    yield transport
    app.dependency_overrides.pop(get_transport, None)


def _link_events(seeded):
    return [e for e in seeded["db"].query(AuditEvent).all() if e.action == "merchandise_request.hubspot_linked"]


def test_links_records_after_ticket_creation_with_actual_requester(
    client_factory, seeded, linking_fake, settings_override
):
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 201 and resp.json()["status"] == "SUBMITTED"
    assert linking_fake.links == [("9001", "cu.a@example.com")]
    (event,) = _link_events(seeded)
    assert event.details["hubspot_contact"] == LINK_LINKED and event.details["hubspot_company_id"] == "701"
    assert event.details["reference"] == resp.json()["reference"] and event.details["status"] == "SUBMITTED"


def test_link_crash_never_changes_a_submitted_request(client_factory, seeded, linking_fake, settings_override):
    linking_fake.link_result = RuntimeError("association API exploded")
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 201
    assert resp.json()["status"] == "SUBMITTED" and resp.json()["hubspot_ticket_id"] == "9001"
    row = seeded["db"].query(MerchandiseRequest).one()
    seeded["db"].refresh(row)
    assert row.status == "SUBMITTED" and row.hubspot_ticket_id == "9001"
    assert len(linking_fake.created) == 1  # no retry of the ticket


def test_unmatched_requester_is_recorded_not_guessed(client_factory, seeded, linking_fake, settings_override):
    linking_fake.link_result = LinkResult(contact=LINK_NO_MATCH, company=LINK_NO_CONTACT)
    _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    (event,) = _link_events(seeded)
    assert event.details["hubspot_contact"] == LINK_NO_MATCH
    assert event.details["hubspot_company"] == LINK_NO_CONTACT
    assert event.details["hubspot_company_id"] is None


@pytest.mark.parametrize(
    "outcome",
    [HubSpotDefiniteFailure("http_400", "x"), HubSpotAmbiguousOutcome("timeout", "x")],
)
def test_no_linking_when_the_ticket_was_not_confirmed(
    client_factory, seeded, linking_fake, settings_override, outcome
):
    linking_fake.create_result = outcome
    _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert linking_fake.links == [] and _link_events(seeded) == []


def test_reconciled_ticket_is_linked_once(client_factory, seeded, linking_fake, settings_override):
    linking_fake.create_result = HubSpotAmbiguousOutcome("timeout", "x")
    req = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id)).json()
    assert linking_fake.links == []
    linking_fake.search_result = "7777"
    done = client_factory("admin").post(f"/api/v1/admin/merchandise-requests/{req['id']}/reconcile").json()
    assert done["status"] == "SUBMITTED"
    assert linking_fake.links == [("7777", "cu.a@example.com")]


def test_null_transport_never_links(client_factory, seeded, settings_override):
    app.dependency_overrides[get_transport] = lambda: NullTicketTransport()
    try:
        resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    finally:
        app.dependency_overrides.pop(get_transport, None)
    assert resp.json()["status"] == "RECORDED_ONLY"
    assert _link_events(seeded) == []


# --------------------------------------------------------------------------- #
# v2.21.0 read-only HubSpot configuration check                               #
# --------------------------------------------------------------------------- #
@pytest.fixture()
def checker():
    calls = []

    def run():
        calls.append(1)
        return [
            {"check": "credential", "status": "PASS", "detail": "Authenticated to HubSpot portal 24039514."},
            {"check": "pipeline", "status": "NOT_CONFIGURED", "detail": "HUBSPOT_TICKET_PIPELINE_ID is not set."},
        ]

    app.dependency_overrides[get_hubspot_checker] = lambda: run
    yield calls
    app.dependency_overrides.pop(get_hubspot_checker, None)


def test_hubspot_check_for_log_viewers(client_factory, seeded, settings_override, checker):
    resp = client_factory("admin").get("/api/v1/admin/merchandise-requests/hubspot-check")
    assert resp.status_code == 200
    body = resp.json()
    assert body["transport"] == "null" and body["test_tickets"] is False and body["link_records"] is True
    assert body["live_requesters"] == 0 and body["ready"] is False
    assert [c["status"] for c in body["checks"]] == ["PASS", "NOT_CONFIGURED"]
    assert checker == [1]


@pytest.mark.parametrize("user_key", ["client_user_a", "manager_wide_a", "diji_cs_ab", "no_relationship"])
def test_hubspot_check_requires_merchandise_requests_view(
    client_factory, seeded, settings_override, checker, user_key
):
    assert client_factory(user_key).get("/api/v1/admin/merchandise-requests/hubspot-check").status_code == 403
    assert checker == []


def test_hubspot_check_never_returns_the_credential(client_factory, seeded, checker):
    settings = Settings(environment="test", hubspot_transport="null", hubspot_access_token="super-secret-token")
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        resp = client_factory("admin").get("/api/v1/admin/merchandise-requests/hubspot-check")
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert resp.status_code == 200 and "super-secret-token" not in resp.text


# --------------------------------------------------------------------------- #
# v2.21.0 live-requester allowlist: unrelated users never create live tickets #
# --------------------------------------------------------------------------- #
@pytest.fixture()
def live_for_cu_a():
    settings = Settings(
        environment="test",
        hubspot_transport="hubspot",
        hubspot_allow_in_dev=True,
        hubspot_test_tickets=True,
        hubspot_access_token="t",
        hubspot_ticket_pipeline_id="1",
        hubspot_ticket_stage_id="2",
        hubspot_live_requesters="CU.A@example.com",
        merchandise_max_requests_per_user_per_hour=10,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def _recorded_events(seeded):
    return [e for e in seeded["db"].query(AuditEvent).all() if e.action == "merchandise_request.recorded"]


def test_unlisted_requester_is_recorded_only_and_never_reaches_hubspot(
    client_factory, seeded, fake, live_for_cu_a
):
    resp = _post(client_factory("manager_wide_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 201 and resp.json()["status"] == "RECORDED_ONLY"
    assert resp.json()["hubspot_ticket_id"] is None
    assert "HubSpot submission is disabled" in resp.json()["message"]
    assert fake.created == [] and fake.searches == []
    (event,) = _recorded_events(seeded)
    assert event.details["transport"] == "null_requester_not_allowed"


def test_named_requester_reaches_the_live_transport(client_factory, seeded, fake, live_for_cu_a):
    resp = _post(client_factory("client_user_a"), _body(seeded["clients"]["a"].id))
    assert resp.status_code == 201 and resp.json()["status"] == "SUBMITTED"
    assert len(fake.created) == 1 and fake.created[0].subject.startswith("[TEST - CUSTOMER PORTAL V2]")


def test_unlisted_requester_retrying_a_failed_form_is_still_recorded_only(
    client_factory, seeded, fake, live_for_cu_a
):
    key = uuid.uuid4()
    body = _body(seeded["clients"]["a"].id, key=key)
    first = _post(client_factory("manager_wide_a"), body)
    again = _post(client_factory("manager_wide_a"), body)
    assert first.json()["status"] == again.json()["status"] == "RECORDED_ONLY"
    assert fake.created == []


def test_catalogue_tells_each_requester_whether_a_ticket_will_be_created(client_factory, seeded, live_for_cu_a):
    named = client_factory("client_user_a").get("/api/v1/merchandise/catalogue").json()
    other = client_factory("manager_wide_a").get("/api/v1/merchandise/catalogue").json()
    assert named["ticket_mode"] == "hubspot" and other["ticket_mode"] == "null"


def test_hubspot_check_reports_the_number_of_named_requesters(client_factory, seeded, live_for_cu_a, checker):
    body = client_factory("admin").get("/api/v1/admin/merchandise-requests/hubspot-check").json()
    assert body["live_requesters"] == 1 and "CU.A@example.com".lower() not in str(body).lower()
