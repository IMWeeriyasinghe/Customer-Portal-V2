"""HubSpot ticket client (v2.17.0): payload shape, failure classification and
secret hygiene, all against httpx.MockTransport - no network."""
import json
import logging

import httpx
import pytest

from app.core.config import Settings
from app.integrations.hubspot.client import (
    HubSpotAmbiguousOutcome,
    HubSpotDefiniteFailure,
    HubSpotTicketTransport,
    NullTicketTransport,
    TicketDraft,
    get_ticket_transport,
)

TOKEN = "pat-na1-not-a-real-token-0000"
DRAFT = TicketDraft(
    reference="MR-ABCD1234", subject="[MR-ABCD1234] Merchandise request — T-Shirt — Acme", content="body"
)


def _settings(**overrides) -> Settings:
    base = dict(
        environment="test", hubspot_transport="hubspot", hubspot_allow_in_dev=True, hubspot_test_tickets=True,
        hubspot_live_requesters="tester@example.com",
        hubspot_access_token=TOKEN, hubspot_ticket_pipeline_id="111", hubspot_ticket_stage_id="222",
    )
    base.update(overrides)
    return Settings(**base)


def _transport(handler, **overrides) -> HubSpotTicketTransport:
    settings = _settings(**overrides)
    http = httpx.Client(base_url="https://api.hubapi.com", transport=httpx.MockTransport(handler))
    return HubSpotTicketTransport(settings, http=http)


def test_create_ticket_payload_and_auth():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(201, json={"id": "12345"})

    ticket = _transport(handler, hubspot_ticket_owner_id="999").create_ticket(DRAFT)
    assert ticket == "12345"
    assert seen["path"] == "/crm/v3/objects/tickets"
    assert seen["auth"] == f"Bearer {TOKEN}"
    props = seen["body"]["properties"]
    assert props == {
        "subject": DRAFT.subject,
        "content": "body",
        "hs_pipeline": "111",
        "hs_pipeline_stage": "222",
        "hubspot_owner_id": "999",
        "portal_request_reference": "MR-ABCD1234",
    }


def test_reference_property_can_be_disabled():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(201, json={"id": "1"})

    _transport(handler, hubspot_request_reference_property="").create_ticket(DRAFT)
    assert "portal_request_reference" not in seen["body"]["properties"]


def _raises(exc):
    def handler(request):
        raise exc

    return handler


def _responds(status, **kwargs):
    return lambda request: httpx.Response(status, **kwargs)


@pytest.mark.parametrize(
    ("handler", "expected", "code"),
    [
        (_raises(httpx.ConnectError("refused")), HubSpotDefiniteFailure, "connect_failed"),
        (_raises(httpx.ConnectTimeout("slow dns")), HubSpotDefiniteFailure, "connect_failed"),
        (_raises(httpx.ReadTimeout("no answer")), HubSpotAmbiguousOutcome, "timeout"),
        (_raises(httpx.RemoteProtocolError("dropped")), HubSpotAmbiguousOutcome, "transport_error"),
        (_responds(500), HubSpotAmbiguousOutcome, "http_500"),
        (_responds(503), HubSpotAmbiguousOutcome, "http_503"),
        (_responds(400, json={"message": "bad"}), HubSpotDefiniteFailure, "http_400"),
        (_responds(401), HubSpotDefiniteFailure, "http_401"),
        (_responds(429), HubSpotDefiniteFailure, "http_429"),
        (_responds(201, content=b"not json"), HubSpotAmbiguousOutcome, "bad_response"),
    ],
)
def test_failure_classification(handler, expected, code):
    with pytest.raises(expected) as info:
        _transport(handler).create_ticket(DRAFT)
    assert info.value.code == code


def test_token_never_appears_in_errors_or_logs(caplog):
    caplog.set_level(logging.DEBUG)

    def handler(request):
        return httpx.Response(500, json={"echo": request.headers["Authorization"]})

    with pytest.raises(HubSpotAmbiguousOutcome) as info:
        _transport(handler).create_ticket(DRAFT)
    assert TOKEN not in str(info.value) and TOKEN not in info.value.message
    assert TOKEN not in caplog.text


def test_search_by_reference_property_and_subject_fallback():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"total": 1, "results": [{"id": "77"}]})

    assert _transport(handler).find_ticket_by_reference("MR-ABCD1234") == "77"
    assert bodies[0]["filterGroups"][0]["filters"][0] == {
        "propertyName": "portal_request_reference", "operator": "EQ", "value": "MR-ABCD1234",
    }
    _transport(handler, hubspot_request_reference_property="").find_ticket_by_reference("MR-ABCD1234")
    assert bodies[1]["filterGroups"][0]["filters"][0]["operator"] == "CONTAINS_TOKEN"


def test_search_not_found_returns_none():
    transport = _transport(_responds(200, json={"total": 0, "results": []}))
    assert transport.find_ticket_by_reference("MR-X") is None


def test_transport_selection():
    assert isinstance(get_ticket_transport(Settings(environment="test")), NullTicketTransport)
    assert isinstance(get_ticket_transport(_settings()), HubSpotTicketTransport)
