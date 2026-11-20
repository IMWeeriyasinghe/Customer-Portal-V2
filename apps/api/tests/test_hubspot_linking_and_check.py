"""
v2.21.0 HubSpot Contact/Company linking and the read-only configuration
check - all against httpx.MockTransport, no network, no live HubSpot.
"""

import json

import httpx
import pytest

from app.core.config import Settings
from app.integrations.hubspot.client import (
    ASSOC_TICKET_TO_COMPANY,
    ASSOC_TICKET_TO_CONTACT,
    LINK_AMBIGUOUS,
    LINK_FAILED,
    LINK_LINKED,
    LINK_NO_CONTACT,
    LINK_NO_MATCH,
    LINK_SKIPPED,
    READY_REQUIRED_CHECKS,
    HubSpotTicketTransport,
    NullTicketTransport,
    check_hubspot_configuration,
    hubspot_ready,
)

TOKEN = "pat-na1-not-a-real-token-0000"


def _settings(**overrides) -> Settings:
    base = dict(
        environment="test",
        hubspot_transport="hubspot",
        hubspot_allow_in_dev=True,
        hubspot_test_tickets=True,
        hubspot_live_requesters="tester@example.com",
        hubspot_access_token=TOKEN,
        hubspot_ticket_pipeline_id="0",
        hubspot_ticket_stage_id="1",
    )
    base.update(overrides)
    return Settings(**base)


class Recorder:
    """Scripted HubSpot: routes by (method, path); records every request."""

    def __init__(self, routes: dict):
        self.routes = routes
        self.calls: list[tuple[str, str, object]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, body))
        for (method, path), result in self.routes.items():
            if request.method == method and request.url.path == path:
                if isinstance(result, Exception):
                    raise result
                return result
        return httpx.Response(404, json={"category": "OBJECT_NOT_FOUND"})


def _transport(rec: Recorder, **overrides) -> HubSpotTicketTransport:
    http = httpx.Client(base_url="https://api.hubapi.com", transport=httpx.MockTransport(rec))
    return HubSpotTicketTransport(_settings(**overrides), http=http)


SEARCH = ("POST", "/crm/v3/objects/contacts/search")
CO_LOOKUP = ("GET", "/crm/v4/objects/contacts/501/associations/companies")
PUT_CONTACT = ("PUT", "/crm/v4/objects/tickets/9001/associations/contacts/501")
PUT_COMPANY = ("PUT", "/crm/v4/objects/tickets/9001/associations/companies/701")


def _ok_routes(replace=None):
    routes = {
        SEARCH: httpx.Response(200, json={"total": 1, "results": [{"id": "501"}]}),
        CO_LOOKUP: httpx.Response(200, json={"results": [{"toObjectId": 701}]}),
        PUT_CONTACT: httpx.Response(200, json={}),
        PUT_COMPANY: httpx.Response(200, json={}),
    }
    routes.update(replace or {})
    return routes


# --------------------------------------------------------------------------- #
# link_records                                                                #
# --------------------------------------------------------------------------- #
def test_links_single_contact_and_its_single_company():
    rec = Recorder(_ok_routes())
    result = _transport(rec).link_records("9001", " Requester@Client.Example ")
    assert (result.contact, result.company) == (LINK_LINKED, LINK_LINKED)
    assert (result.contact_id, result.company_id) == ("501", "701")
    search = rec.calls[0]
    assert search[2]["filterGroups"][0]["filters"][0] == {
        "propertyName": "email",
        "operator": "EQ",
        "value": "requester@client.example",  # normalised, exact match only
    }
    puts = {(m, p): b for m, p, b in rec.calls if m == "PUT"}
    assert puts[PUT_CONTACT] == [
        {"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": ASSOC_TICKET_TO_CONTACT}
    ]
    assert puts[PUT_COMPANY] == [
        {"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": ASSOC_TICKET_TO_COMPANY}
    ]


def test_never_creates_contacts_or_companies():
    rec = Recorder(_ok_routes({SEARCH: httpx.Response(200, json={"total": 0, "results": []})}))
    _transport(rec).link_records("9001", "nobody@client.example")
    creates = [
        (m, p)
        for m, p, _ in rec.calls
        if m == "POST" and p in ("/crm/v3/objects/contacts", "/crm/v3/objects/companies")
    ]
    assert creates == []
    assert all(m != "PATCH" and m != "DELETE" for m, _, _ in rec.calls)


def test_no_contact_means_no_company_lookup():
    rec = Recorder(_ok_routes({SEARCH: httpx.Response(200, json={"total": 0, "results": []})}))
    result = _transport(rec).link_records("9001", "nobody@client.example")
    assert (result.contact, result.company) == (LINK_NO_MATCH, LINK_NO_CONTACT)
    assert [c[:2] for c in rec.calls] == [SEARCH]


def test_multiple_contacts_is_ambiguous_and_links_nothing():
    rec = Recorder(_ok_routes({SEARCH: httpx.Response(200, json={"results": [{"id": "501"}, {"id": "502"}]})}))
    result = _transport(rec).link_records("9001", "shared@client.example")
    assert (result.contact, result.company) == (LINK_AMBIGUOUS, LINK_NO_CONTACT)
    assert not [c for c in rec.calls if c[0] == "PUT"]


def test_contact_with_several_companies_links_contact_only():
    rec = Recorder(
        _ok_routes({CO_LOOKUP: httpx.Response(200, json={"results": [{"toObjectId": 701}, {"toObjectId": 702}]})})
    )
    result = _transport(rec).link_records("9001", "requester@client.example")
    assert (result.contact, result.company) == (LINK_LINKED, LINK_AMBIGUOUS)
    assert [c[:2] for c in rec.calls if c[0] == "PUT"] == [PUT_CONTACT]


def test_contact_with_no_company_links_contact_only():
    rec = Recorder(_ok_routes({CO_LOOKUP: httpx.Response(200, json={"results": []})}))
    result = _transport(rec).link_records("9001", "requester@client.example")
    assert (result.contact, result.company) == (LINK_LINKED, LINK_NO_MATCH)


@pytest.mark.parametrize(
    "replace, expected",
    [
        ({SEARCH: httpx.Response(403, json={"category": "MISSING_SCOPES"})}, (LINK_FAILED, LINK_NO_CONTACT)),
        ({SEARCH: httpx.ReadTimeout("slow")}, (LINK_FAILED, LINK_NO_CONTACT)),
        ({SEARCH: httpx.ConnectError("down")}, (LINK_FAILED, LINK_NO_CONTACT)),
        ({PUT_CONTACT: httpx.Response(400, json={})}, (LINK_FAILED, LINK_LINKED)),
        ({PUT_COMPANY: httpx.ReadTimeout("slow")}, (LINK_LINKED, LINK_FAILED)),
        ({CO_LOOKUP: httpx.Response(500, json={})}, (LINK_LINKED, LINK_FAILED)),
        ({SEARCH: httpx.Response(200, content=b"not json")}, (LINK_FAILED, LINK_NO_CONTACT)),
    ],
)
def test_link_failures_never_raise(replace, expected):
    result = _transport(Recorder(_ok_routes(replace))).link_records("9001", "requester@client.example")
    assert (result.contact, result.company) == expected


def test_linking_can_be_disabled():
    rec = Recorder(_ok_routes())
    result = _transport(rec, hubspot_link_records=False).link_records("9001", "requester@client.example")
    assert (result.contact, result.company) == (LINK_SKIPPED, LINK_SKIPPED)
    assert rec.calls == []


def test_null_transport_links_nothing():
    result = NullTicketTransport().link_records("9001", "requester@client.example")
    assert (result.contact, result.company) == (LINK_SKIPPED, LINK_SKIPPED)


def test_link_uses_short_timeout():
    seen = {}

    def handler(request):
        seen["timeout"] = request.extensions.get("timeout")
        return httpx.Response(200, json={"results": []})

    http = httpx.Client(base_url="https://api.hubapi.com", transport=httpx.MockTransport(handler))
    HubSpotTicketTransport(_settings(hubspot_link_timeout_seconds=2.5), http=http).link_records(
        "9001", "a@b.example"
    )
    assert seen["timeout"]["read"] == 2.5


# --------------------------------------------------------------------------- #
# check_hubspot_configuration (read-only)                                     #
# --------------------------------------------------------------------------- #
PIPELINE = {
    "id": "0",
    "label": "Customer Support Requests Pipeline",
    "stages": [
        {"id": "1", "label": "New/Open", "metadata": {"ticketState": "OPEN"}},
        {"id": "4", "label": "Solved/Closed", "metadata": {"ticketState": "CLOSED"}},
    ],
}


REF_PROPERTY = {
    "name": "portal_request_reference",
    "type": "string",
    "fieldType": "text",
    "hasUniqueValue": True,
    "calculated": False,
    "modificationMetadata": {"readOnlyValue": False},
}
REF_ROUTE = ("GET", "/crm/v3/properties/tickets/portal_request_reference")


def _check_routes(replace=None):
    routes = {
        ("GET", "/account-info/v3/details"): httpx.Response(200, json={"portalId": 24039514}),
        ("GET", "/crm/v3/pipelines/tickets/0"): httpx.Response(200, json=PIPELINE),
        ("GET", "/crm/v3/owners/77"): httpx.Response(200, json={"id": "77"}),
        ("GET", "/crm/v3/properties/tickets/portal_request_reference"): httpx.Response(200, json=REF_PROPERTY),
    }
    routes.update(replace or {})
    return routes


def _run_check(rec: Recorder, **overrides):
    http = httpx.Client(base_url="https://api.hubapi.com", transport=httpx.MockTransport(rec))
    return {c["check"]: c for c in check_hubspot_configuration(_settings(**overrides), http=http)}


def test_check_all_pass_and_get_only():
    rec = Recorder(_check_routes())
    res = _run_check(rec, hubspot_ticket_owner_id="77", hubspot_expected_portal_id="24039514")
    assert {k: v["status"] for k, v in res.items()} == {
        "credential": "PASS",
        "portal": "PASS",
        "pipeline": "PASS",
        "stage": "PASS",
        "owner": "PASS",
        "reference_property": "PASS",
    }
    assert "unique values enforced" in res["reference_property"]["detail"]
    assert {m for m, _, _ in rec.calls} == {"GET"}
    assert TOKEN not in json.dumps(res)


def test_check_wrong_portal_fails():
    res = _run_check(Recorder(_check_routes()), hubspot_expected_portal_id="11111111")
    assert res["portal"]["status"] == "FAIL"


@pytest.mark.parametrize(
    "stage, expected_text",
    [("999", "is not in pipeline"), ("4", "closed stage")],
)
def test_check_bad_stage_fails(stage, expected_text):
    res = _run_check(Recorder(_check_routes()), hubspot_ticket_stage_id=stage)
    assert res["stage"]["status"] == "FAIL" and expected_text in res["stage"]["detail"]


def test_check_missing_pipeline_and_property_fail():
    rec = Recorder(
        _check_routes(
            {
                ("GET", "/crm/v3/pipelines/tickets/0"): httpx.Response(404, json={}),
                ("GET", "/crm/v3/properties/tickets/portal_request_reference"): httpx.Response(404, json={}),
            }
        )
    )
    res = _run_check(rec)
    assert res["pipeline"]["status"] == "FAIL"
    assert "stage" not in res  # cannot verify a stage of an unreadable pipeline
    assert res["reference_property"]["status"] == "FAIL"
    assert "would be rejected" in res["reference_property"]["detail"]


def test_check_rejected_credential_stops_early():
    rec = Recorder(_check_routes({("GET", "/account-info/v3/details"): httpx.Response(401, json={})}))
    res = _run_check(rec)
    assert list(res) == ["credential"] and res["credential"]["status"] == "FAIL"
    assert len(rec.calls) == 1


def test_check_without_credential_or_destination():
    assert check_hubspot_configuration(Settings(environment="test"))[0]["status"] == "NOT_CONFIGURED"
    rec = Recorder(_check_routes())
    res = _run_check(
        rec,
        hubspot_transport="null",
        hubspot_ticket_pipeline_id="",
        hubspot_ticket_stage_id="",
        hubspot_request_reference_property="",
    )
    assert res["pipeline"]["status"] == "NOT_CONFIGURED"
    assert res["owner"]["status"] == "NOT_CONFIGURED"
    assert res["reference_property"]["status"] == "NOT_CONFIGURED"


def test_check_network_error_is_reported_not_raised():
    rec = Recorder(_check_routes({("GET", "/account-info/v3/details"): httpx.ConnectError("down")}))
    res = _run_check(rec)
    assert res["credential"]["status"] == "FAIL" and "no response" in res["credential"]["detail"]


@pytest.mark.parametrize("route", [("GET", "/account-info/v3/details"), ("GET", "/crm/v3/pipelines/tickets/0")])
def test_check_non_json_success_is_reported_not_raised(route):
    rec = Recorder(_check_routes({route: httpx.Response(200, text="<html>proxy page</html>")}))
    res = _run_check(rec)
    failed = "credential" if route[1].startswith("/account") else "pipeline"
    assert res[failed]["status"] == "FAIL" and "no response" in res[failed]["detail"]


def test_check_closes_the_client_it_creates(monkeypatch):
    rec = Recorder(_check_routes())
    made: list[httpx.Client] = []
    real_client = httpx.Client

    def factory(**kwargs):
        made.append(real_client(transport=httpx.MockTransport(rec), **kwargs))
        return made[-1]

    monkeypatch.setattr(httpx, "Client", factory)
    res = {c["check"]: c for c in check_hubspot_configuration(_settings())}
    assert res["credential"]["status"] == "PASS"
    assert len(made) == 1 and made[0].is_closed


# --------------------------------------------------------------------------- #
# Reference property: existing vs. actually enforcing unique values          #
# --------------------------------------------------------------------------- #
def _ref_check(**prop_overrides):
    prop = {**REF_PROPERTY, **prop_overrides}
    rec = Recorder(_check_routes({REF_ROUTE: httpx.Response(200, json=prop)}))
    res = _run_check(rec, hubspot_expected_portal_id="24039514")
    return res, list(res.values())


def test_unique_single_line_text_property_passes_and_is_ready():
    res, checks = _ref_check()
    assert res["reference_property"]["status"] == "PASS"
    assert "unique values enforced" in res["reference_property"]["detail"]
    assert hubspot_ready(checks) is True


def test_existing_but_non_unique_property_is_a_warning_and_not_ready():
    res, checks = _ref_check(hasUniqueValue=False)
    assert res["reference_property"]["status"] == "WARN"
    assert "does NOT require unique values" in res["reference_property"]["detail"]
    assert "unique values enforced" not in res["reference_property"]["detail"]
    assert hubspot_ready(checks) is False


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"type": "number", "fieldType": "number"}, "not single-line"),
        ({"type": "string", "fieldType": "textarea"}, "not single-line"),
        ({"type": "enumeration", "fieldType": "select"}, "not single-line"),
        ({"calculated": True}, "read-only or calculated"),
        ({"modificationMetadata": {"readOnlyValue": True}}, "read-only or calculated"),
    ],
)
def test_unusable_property_fails_even_when_unique(overrides, expected):
    res, checks = _ref_check(**overrides)
    assert res["reference_property"]["status"] == "FAIL" and expected in res["reference_property"]["detail"]
    assert hubspot_ready(checks) is False


def test_missing_property_and_blank_setting_are_not_ready():
    rec = Recorder(_check_routes({REF_ROUTE: httpx.Response(404, json={"category": "OBJECT_NOT_FOUND"})}))
    checks = list(_run_check(rec, hubspot_expected_portal_id="24039514").values())
    assert hubspot_ready(checks) is False
    rec = Recorder(_check_routes())
    res = _run_check(rec, hubspot_expected_portal_id="24039514", hubspot_request_reference_property="")
    assert res["reference_property"]["status"] == "NOT_CONFIGURED"
    assert hubspot_ready(list(res.values())) is False


def test_unpinned_portal_is_reported_and_not_ready():
    res = _run_check(Recorder(_check_routes()))
    assert res["portal"]["status"] == "NOT_CONFIGURED"
    assert hubspot_ready(list(res.values())) is False


def test_ready_requires_every_required_check_and_a_non_failing_owner():
    ok = [{"check": n, "status": "PASS", "detail": ""} for n in READY_REQUIRED_CHECKS]
    assert hubspot_ready([*ok, {"check": "owner", "status": "NOT_CONFIGURED", "detail": ""}]) is True
    assert hubspot_ready([*ok, {"check": "owner", "status": "FAIL", "detail": ""}]) is False
    for name in READY_REQUIRED_CHECKS:
        for status in ("WARN", "FAIL", "NOT_CONFIGURED"):
            changed = [dict(c, status=status) if c["check"] == name else c for c in ok]
            owner = [{"check": "owner", "status": "PASS", "detail": ""}]
            assert hubspot_ready(changed + owner) is False, (name, status)


# --------------------------------------------------------------------------- #
# Live-requester allowlist (controlled testing)                              #
# --------------------------------------------------------------------------- #
LIVE = dict(
    hubspot_transport="hubspot",
    hubspot_allow_in_dev=True,
    hubspot_test_tickets=True,
    hubspot_access_token="t",
    hubspot_ticket_pipeline_id="1",
    hubspot_ticket_stage_id="2",
)
PROD_BASE = dict(
    environment="prod",
    database_url="mssql+pyodbc://@s.database.windows.net/db?driver=ODBC+Driver+18+for+SQL+Server",
    entra_tenant_id="11111111-1111-1111-1111-111111111111",
    entra_api_audience="api://22222222-2222-2222-2222-222222222222",
    entra_allowed_issuers="https://login.microsoftonline.com/tenant/v2.0",
    portal_public_url="https://customerportal.dijitalteam.com",
)


@pytest.mark.parametrize("environment", ["test", "dev"])
def test_live_transport_outside_prod_requires_named_requesters(environment):
    with pytest.raises(ValueError, match="HUBSPOT_LIVE_REQUESTERS"):
        Settings(environment=environment, **LIVE)
    with pytest.raises(ValueError, match="HUBSPOT_LIVE_REQUESTERS"):
        Settings(environment=environment, **LIVE, hubspot_live_requesters=" , ")
    s = Settings(environment=environment, **LIVE, hubspot_live_requesters="tester@example.com")
    assert s.hubspot_live_requester_emails == {"tester@example.com"}


def test_allowlist_matching_is_exact_and_case_insensitive():
    s = Settings(environment="test", **LIVE, hubspot_live_requesters=" Tester@Example.com ,second@example.com")
    assert s.hubspot_requester_allowed("tester@example.com") is True
    assert s.hubspot_requester_allowed("TESTER@EXAMPLE.COM ") is True
    assert s.hubspot_requester_allowed("second@example.com") is True
    assert s.hubspot_requester_allowed("other@example.com") is False
    assert s.hubspot_requester_allowed("tester@example.com.evil") is False
    assert s.hubspot_requester_allowed("") is False
    assert s.hubspot_requester_allowed(None) is False


def test_no_allowlist_means_no_restriction():
    assert Settings(environment="test").hubspot_requester_allowed("anyone@example.com") is True


def test_allowlist_is_refused_in_prod_and_prod_needs_none():
    with pytest.raises(ValueError, match="refused in prod"):
        Settings(**PROD_BASE, hubspot_live_requesters="tester@example.com")
    prod = Settings(
        **PROD_BASE,
        hubspot_transport="hubspot",
        hubspot_access_token="t",
        hubspot_ticket_pipeline_id="1",
        hubspot_ticket_stage_id="2",
    )
    assert prod.hubspot_requester_allowed("customer@example.com") is True
