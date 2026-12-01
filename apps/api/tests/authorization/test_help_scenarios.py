"""The spec's example questions and scenarios A-O, with the real guides and each person's own access."""
from dataclasses import replace

import pytest

from app.core.config import Settings, get_settings
from app.help_centre import catalogue
from app.help_centre.assistant import FALLBACK, LIVE_DATA
from app.main import app
from app.models.rbac import PERM_PORTAL_INVITATIONS_MANAGE, UserPermissionGrant

CUSTOMER, ADMIN = "client_user_a", "admin"


@pytest.fixture(autouse=True)
def environment():
    values = {"environment": "test", "app_version": "2.26.0", "hubspot_transport": "null"}
    values |= {"merchandise_requests_enabled": True, "client_documents_enabled": True}
    holder = {"settings": Settings(**values)}
    app.dependency_overrides[get_settings] = lambda: holder["settings"]
    yield holder
    app.dependency_overrides.pop(get_settings, None)


def _ask(c, query: str, **extra) -> dict:
    response = c.post("/api/v1/help/assistant", json={"query": query, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def _offered(reply: dict) -> list[str]:
    return [reply["article_id"]] if reply["article_id"] else [c["article_id"] for c in reply["choices"]]


ONBOARDING = {"customer-onboarding", "eligible-recipients", "preassignments", "entra-match", "invitation-send",
              "sign-in-problems", "workflow-check-access", "missing-team-data", "sign-in", "portal-invitations"}
ACCESS = {"workflow-client-manager", "relationships-manage", "users", "effective-access", "manager-scope",
          "impersonation", "team-exclusions"}
DOCS = {"brochures", "client-documents-manage", "workflow-client-document"}

_CUSTOMER_EXAMPLES = [
    *((q, {"merchandise-request", "merchandise-gifts"}) for q in (
        "order merchandise", "T-shirt", "hamper", "voucher")),
    *((q, {"merchandise-track"}) for q in ("where are my orders", "track request", "request status")),
    *((q, {"leave", "leave-balances", "leave-requests", "missing-team-data"}) for q in (
        "check leave", "leave balance", "available holidays", "TOIL", "accrued", "history", "scheduled",
        "what does available balance mean")),
    *((q, DOCS) for q in ("find brochures", "download a document", "where are company documents")),
]
_ADMIN_EXAMPLES = [
    *((q, ONBOARDING) for q in (
        "external user", "guest user", "Entra ID", "user not appearing", "cannot find user",
        "cannot find recipient", "eligible recipient", "preassignment", "customer onboarding",
        "portal invitation", "directory refresh", "customer cannot sign in", "customer cannot see their team",
        "invite external user", "add external user", "Entra invitation")),
    *((q, ACCESS) for q in (
        "assign a manager", "give customer access", "change user permissions", "client-wide", "team-scoped",
        "effective access", "view as", "remove employee visibility")),
    *((q, DOCS) for q in ("client documents", "upload a brochure", "publish a document")),
]


@pytest.mark.parametrize(("query", "accepted"), _CUSTOMER_EXAMPLES)
def test_customer_example_questions(client_factory, query, accepted):
    offered = _offered(_ask(client_factory(CUSTOMER), query))
    assert offered and offered[0] in accepted, offered


@pytest.mark.parametrize(("query", "accepted"), _ADMIN_EXAMPLES)
def test_admin_example_questions(client_factory, query, accepted):
    offered = _offered(_ask(client_factory(ADMIN), query))
    assert offered and offered[0] in accepted, offered


def test_a_ordering_merchandise(client_factory):
    reply = _ask(client_factory(CUSTOMER), "How do I order merchandise?")
    assert (reply["kind"], reply["article_id"]) == ("answer", "merchandise-request")
    assert reply["steps"] and "merchandise" in [d["id"] for d in reply["destinations"]]
    assert reply["navigate_to"] == ""  # an explanation never redirects


def test_b_missing_external_user(client_factory):
    c = client_factory(ADMIN)
    assert "eligible-recipients" in _offered(_ask(c, "I cannot find an external user in Eligible Recipients"))
    text = str(c.get("/api/v1/help/articles/eligible-recipients").json()).lower()
    assert "never" in text and "access" in text  # do not grant access just to fill the list


def test_c_available_leave_balance(client_factory):
    reply = _ask(client_factory(CUSTOMER), "What does available leave balance mean?")
    assert (reply["kind"], reply["article_id"]) == ("answer", "leave-balances")


@pytest.mark.parametrize("query", [
    "How do I grant admin access?", "How do I deactivate a user?", "How do I resend an invitation?",
    "Show me the audit log", "Take me to Derived Access", "open admin merchandise requests",
])
def test_d_a_customer_learns_nothing_about_management(client_factory, query):
    c = client_factory(CUSTOMER)
    reply = _ask(c, query)
    allowed = {a["id"] for cat in c.get("/api/v1/help").json()["categories"] for a in cat["articles"]}
    assert set(_offered(reply)) <= allowed
    for text in ("/admin", "Management", "Portal Administrator", "Derived Access", "audit-log"):
        assert text not in str(reply), text


def test_e_an_ambiguous_question_offers_choices(client_factory):
    reply = _ask(client_factory(ADMIN), "Show me requests")
    assert reply["kind"] in ("choices", "features")
    assert len(reply["choices"] or reply["features"]) >= 2
    assert reply["navigate_to"] == ""


def test_f_an_unsupported_question_gets_the_fallback(client_factory):
    reply = _ask(client_factory(CUSTOMER), "What is the capital of Australia?")
    assert (reply["kind"], reply["text"], reply["article_id"]) == ("fallback", FALLBACK, "")


def test_g_one_change_updates_help_search_and_assistant(client_factory, monkeypatch):
    c = client_factory(CUSTOMER)
    marker = "Wombatberry"
    changed = tuple(
        replace(a, title=f"{marker} calendar", answer=f"{marker} answer.") if a.id == "calendar" else a
        for a in catalogue.ARTICLES
    )
    assert marker not in str(c.get("/api/v1/help").json())
    monkeypatch.setattr(catalogue, "ARTICLES", changed)
    assert c.get("/api/v1/help/articles/calendar").json()["title"] == f"{marker} calendar"
    results = c.post("/api/v1/help/search", json={"query": marker}).json()["results"]
    assert results[0]["article_id"] == "calendar"
    assert marker in _ask(c, f"{marker} calendar")["text"]


def test_h_view_as_uses_the_other_persons_access(client_factory, seeded):
    c = client_factory(ADMIN)
    assert c.get("/api/v1/help/articles/audit-log").status_code == 200
    before = c.get("/api/v1/help").json()
    started = c.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"][CUSTOMER].id), "reason": "help scenario"},
    )
    assert started.status_code in (200, 201), started.text
    headers = {"X-View-As-Session": started.json()["session_key"]}
    assert c.get("/api/v1/help/articles/audit-log", headers=headers).status_code == 404
    during = c.get("/api/v1/help", headers=headers).json()
    assert during["access"] != before["access"]
    assert "/admin" not in str(during)


def test_i_suggestions_follow_the_page(client_factory):
    c = client_factory(CUSTOMER)
    suggest = lambda *ids: c.post(  # noqa: E731
        "/api/v1/help/assistant/suggestions", json={"context_feature_ids": list(ids)}
    ).json()["suggestions"]
    assert suggest("leave") and suggest("leave") != suggest("merchandise")
    assert suggest("audit-log") == suggest()  # a page the person cannot open has no effect


@pytest.mark.parametrize(("query", "expected"), [
    ("how do i ordr merchandice", "merchandise-request"), ("PTO balances", "leave-balances"),
    ("where r my orders", "merchandise-track"), ("pls could you show me how to export leave balances", "leave"),
])
def test_j_synonyms_typos_and_filler(client_factory, query, expected):
    assert expected in _offered(_ask(client_factory(CUSTOMER), query))


def test_k_take_me_to_a_page_rechecks_access(client_factory):
    c = client_factory(CUSTOMER)
    reply = _ask(c, "Take me to Merchandise Requests")
    assert (reply["kind"], reply["navigate_to"]) == ("navigate", "merchandise")
    assert c.get("/api/v1/help/destinations/merchandise").json()["href"] == "/services/merchandise"
    assert c.get("/api/v1/help/destinations/merchandise-admin").status_code == 404


def test_l_a_request_for_a_record_gets_steps_not_data(client_factory):
    reply = _ask(client_factory(CUSTOMER), "What is Nadia's leave balance?")
    assert LIVE_DATA in reply["text"]
    assert "Nadia" not in str(reply)


def test_m_a_permission_change_takes_effect_on_the_next_request(client_factory, seeded):
    c, db = client_factory(CUSTOMER), seeded["db"]
    url = "/api/v1/help/articles/invitation-send"
    assert c.get(url).status_code == 404
    before = c.get("/api/v1/help").json()["access"]
    grant = UserPermissionGrant(
        user_id=seeded["users"][CUSTOMER].id, permission_key=PERM_PORTAL_INVITATIONS_MANAGE, reason="scenario",
    )
    db.add(grant)
    db.commit()
    assert c.get(url).status_code == 200
    assert c.get("/api/v1/help").json()["access"] != before
    db.delete(grant)
    db.commit()
    assert c.get(url).status_code == 404
    assert c.get("/api/v1/help").json()["access"] == before


@pytest.mark.parametrize(("name", "visible"), [("dev", True), ("uat", True), ("prod", False)])
def test_n_an_environment_only_feature_is_hidden_in_production(client_factory, environment, name, visible):
    # Only the name changes: nothing connects to UAT or Production.
    environment["settings"] = environment["settings"].model_copy(update={"environment": name})
    c = client_factory(ADMIN)
    # An exact status, so an unexpected error can never look like "hidden".
    expected = 200 if visible else 404
    for path in ("articles", "destinations", "assets"):
        assert c.get(f"/api/v1/help/{path}/delivery-controls").status_code == expected, path


def test_o_show_me_uses_the_previous_answer_after_a_recheck(client_factory):
    c = client_factory(CUSTOMER)
    first = _ask(c, "What does available leave balance mean?")
    followed = _ask(c, "Show me", previous_article_id=first["article_id"])
    assert (followed["kind"], followed["navigate_to"]) == ("navigate", "leave")
    stale = _ask(c, "Show me", previous_article_id="audit-log")
    assert stale["navigate_to"] == "" and "audit" not in str(stale).lower()
