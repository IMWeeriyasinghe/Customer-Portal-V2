"""Help access: each permission alone, the planned profiles, and agreement with the web app's own tab rules."""
import re
import uuid
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.config import Settings, get_settings
from app.help_centre.catalogue import ARTICLES
from app.help_centre.features import FEATURES, FEATURES_BY_ID
from app.help_centre.service import Viewer, build_view
from app.main import app
from app.models import rbac
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, DIJI_CS
from app.models.rbac import ALL_PERMISSIONS, BASELINE_PERMISSIONS, ROLE_PERMISSIONS
from app.models.view_as import ViewAsSession
from app.services.permissions import PermissionSet
from app.services.scope import ClientRelationship, Scope

_WEB = Path(__file__).resolve().parents[3] / "web"
_SUBTABS = {"acctab": "ACCESS_SUBTAB_PERMISSIONS", "teamtab": "TEAM_SUBTAB_PERMISSIONS"}
_SETTINGS = Settings(
    environment="test", app_version="2.26.0", hubspot_transport="null",
    merchandise_requests_enabled=True, client_documents_enabled=True,
)
_ADMIN_PATH = "/admin"


def _viewer(permissions=(), roles=(), *, assignment="", services=False, env="test", **scope) -> Viewer:
    client = uuid.uuid4()
    relationships = []
    if assignment:
        kind, _, manager_scope = assignment.partition(":")
        relationships = [ClientRelationship(
            client_id=client, assignment_type=kind, manager_scope=manager_scope or None,
        )]
    return Viewer(
        scope=Scope(
            user_id=uuid.uuid4(), is_portal_admin=scope.pop("is_portal_admin", False),
            client_relationships=relationships, visible_client_ids={client} if assignment else set(), **scope,
        ),
        permissions=PermissionSet(frozenset({*BASELINE_PERMISSIONS, *permissions}), frozenset(roles)),
        client_services={"brochures": [client], "merchandise": [client]} if services else {},
        settings=_SETTINGS.model_copy(update={"environment": env}),
    )


def _view(viewer: Viewer):
    return build_view(viewer, ARTICLES)


def _management(view) -> set[str]:
    return {f for f, feature in view.features.items() if feature.href.startswith(_ADMIN_PATH)}


# --- Agreement with the web app ------------------------------------------- #
def _web_rules() -> dict[str, dict[str, set[str]]]:
    api = (_WEB / "lib/api.ts").read_text(encoding="utf-8")
    keys = dict(re.findall(r'^  (\w+): "([a-z_]+\.[a-z_]+)",$', api, re.M))
    source = (_WEB / "components/AdminView.tsx").read_text(encoding="utf-8")
    source = re.sub(r"//[^\n]*", "", source)
    rules = {}
    for name in ("CATEGORY_PERMISSIONS", *_SUBTABS.values()):
        body = re.search(rf"const {name}\b[^=]*= \{{(.*?)\n\}}", source, re.S)
        assert body, f"{name} was not found in AdminView.tsx"
        rules[name] = {
            tab: {keys[k] for k in re.findall(r"PERMISSIONS\.(\w+)", held)}
            for tab, held in re.findall(r"(\w+): \[(.*?)\]", body[1], re.S)
        }
    return rules


def test_the_web_rules_were_read():
    rules = _web_rules()
    assert len(rules["CATEGORY_PERMISSIONS"]) == 11
    assert len(rules["ACCESS_SUBTAB_PERMISSIONS"]) == 5 and len(rules["TEAM_SUBTAB_PERMISSIONS"]) == 2
    assert all(held for group in rules.values() for held in group.values())


# These need more than their tab's permission (see the Invitations and Audit sub-tabs in AdminView).
_STRICTER = {"delivery-test", "audit-retention"}


@pytest.mark.parametrize("key", ALL_PERMISSIONS)
def test_each_permission_alone_offers_exactly_the_pages_the_web_app_opens(key):
    rules = _web_rules()
    opened = {tab for tab, held in rules["CATEGORY_PERMISSIONS"].items() if key in held}
    expected = set()
    for feature in FEATURES:
        if not feature.href.startswith(_ADMIN_PATH) or feature.id in _STRICTER:
            continue
        query = {k: v[0] for k, v in parse_qs(urlsplit(feature.href).query).items()}
        allowed = bool(opened) if query["tab"] == "overview" else query["tab"] in opened
        for param, name in _SUBTABS.items():
            if param in query:
                allowed = allowed and key in rules[name][query[param]]
        if allowed:
            expected.add(feature.id)
    assert _management(_view(_viewer([key]))) - _STRICTER == expected


def test_the_stricter_pages():
    invite, test = rbac.PERM_PORTAL_INVITATIONS_MANAGE, rbac.PERM_PORTAL_INVITATIONS_TEST_DELIVERY
    for held, visible in (([invite], False), ([test], False), ([invite, test], True)):
        assert ("delivery-test" in _view(_viewer(held)).features) is visible
    assert "audit-retention" not in _view(_viewer([rbac.PERM_OPERATIONAL_AUDIT_VIEW])).features
    assert "audit-retention" in _view(_viewer([rbac.PERM_SECURITY_AUDIT_VIEW])).features


@pytest.mark.parametrize("key", ALL_PERMISSIONS)
def test_each_permission_alone_never_shows_a_management_guide_without_its_page(key):
    view = _view(_viewer([key]))
    original = {a.id: a for a in ARTICLES}
    for article in view.articles.values():
        pages = [f for f in original[article.id].feature_ids if FEATURES_BY_ID[f].href.startswith(_ADMIN_PATH)]
        if pages:
            assert set(pages) & set(article.feature_ids), f"{key} shows {article.id} but not its page"
        if not _management(view):
            assert not article.category.startswith("management"), article.id


# --- Profiles -------------------------------------------------------------- #
PROFILES = {
    "client user": (_viewer(assignment=CLIENT_USER, services=True), True, False),
    "client-wide manager": (_viewer(assignment=f"{CLIENT_MANAGER}:CLIENT_WIDE", services=True), True, False),
    "team-scoped manager": (_viewer(assignment=f"{CLIENT_MANAGER}:TEAM_SCOPED", services=True), True, False),
    "diji cs": (_viewer(assignment=DIJI_CS), False, False),
    "business partner": (_viewer(derived_business_partner=True), False, False),
    "organisation-wide viewer": (_viewer(roles=[rbac.ROLE_ORG_WIDE_VIEWER]), False, False),
    **{
        name: (_viewer(ROLE_PERMISSIONS[role], [role]), False, True)
        for name, role in (
            ("content editor", rbac.ROLE_PORTAL_CONTENT_EDITOR),
            ("operations manager", rbac.ROLE_PORTAL_OPERATIONS_MANAGER),
            ("portal administrator", rbac.ROLE_PORTAL_ADMINISTRATOR),
        )
    },
    "view-only direct grant": (_viewer([rbac.PERM_ACCESS_USERS_VIEW]), False, True),
    "manage direct grant": (_viewer([rbac.PERM_ACCESS_USERS_MANAGE]), False, True),
    "several roles": (
        _viewer(
            [*ROLE_PERMISSIONS[rbac.ROLE_PORTAL_CONTENT_EDITOR],
             *ROLE_PERMISSIONS[rbac.ROLE_PORTAL_OPERATIONS_MANAGER]],
            [rbac.ROLE_PORTAL_CONTENT_EDITOR, rbac.ROLE_PORTAL_OPERATIONS_MANAGER],
        ), False, True,
    ),
    "no relationships": (_viewer(), False, False),
}


@pytest.mark.parametrize("name", PROFILES)
def test_profile_sees_the_right_kinds_of_help(name):
    viewer, services, management = PROFILES[name]
    view = _view(viewer)
    assert {"dashboard", "leave", "assigned-team", "getting-started"} <= set(view.articles)
    assert ("merchandise-request" in view.articles) is services
    assert ("brochures" in view.articles) is services
    assert bool(_management(view)) is management
    assert any(a.category.startswith("management") for a in view.articles.values()) is management


def test_several_roles_see_everything_either_role_sees():
    def articles(name):
        return set(_view(PROFILES[name][0]).articles)

    assert articles("several roles") >= articles("content editor") | articles("operations manager")


def test_view_access_never_includes_change_instructions_or_pictures():
    view, manage = (_view(PROFILES[n][0]) for n in ("view-only direct grant", "manage direct grant"))
    seen = {b.id for b in view.articles["users"].blocks}
    assert "status" in {b.id for b in manage.articles["users"].blocks}
    assert not seen & {"status", "roles"}
    assert "users" not in view.figure_ids
    # Changing roles needs the Portal Administrator role, even with permission to manage users.
    assert "roles" not in {b.id for b in manage.articles["users"].blocks}
    assert "users" not in manage.figure_ids
    assert "users" in _view(PROFILES["portal administrator"][0]).figure_ids


# --- Sessions ---------------------------------------------------------------- #
@pytest.fixture
def real_settings():
    app.dependency_overrides[get_settings] = lambda: _SETTINGS
    yield
    app.dependency_overrides.pop(get_settings, None)


def _start_view_as(c, seeded, key="client_user_a"):
    r = c.post("/api/v1/admin/view-as", json={
        "target_user_id": str(seeded["users"][key].id), "reason": "help access test",
    })
    assert r.status_code in (200, 201), r.text
    return r.json()["id"], {"X-View-As-Session": r.json()["session_key"]}


def test_an_expired_view_as_session_returns_to_the_signed_in_persons_own_help(
    client_factory, seeded, real_settings
):
    """
    The whole app falls back to the signed-in person when View-As expires.
    Help must match that, and its fingerprint must change so the browser
    drops what it loaded for the other person.
    """
    c, db = client_factory("admin"), seeded["db"]
    own = c.get("/api/v1/help").json()
    session_id, headers = _start_view_as(c, seeded)
    during = c.get("/api/v1/help", headers=headers).json()
    assert during["access"] != own["access"]
    assert c.get("/api/v1/help/articles/audit-log", headers=headers).status_code == 404
    session = db.get(ViewAsSession, uuid.UUID(session_id))
    session.expires_at = session.started_at - timedelta(minutes=1)
    db.commit()
    assert c.get("/api/v1/me", headers=headers).json()["viewing_as"] is None
    assert c.get("/api/v1/help", headers=headers).json() == own


def test_a_prospective_view_has_core_and_eligible_service_help_only():
    """Someone who has not signed in yet has no ordinary permissions at all."""
    viewer = _viewer(assignment=CLIENT_USER, services=True)
    view = _view(replace(viewer, permissions=PermissionSet(frozenset(), frozenset())))
    assert {"dashboard", "leave", "merchandise-request", "brochures"} <= set(view.articles)
    assert not _management(view)
    assert not any(a.category.startswith("management") for a in view.articles.values())


def test_signed_out_callers_cannot_load_images_or_tours(client_factory, real_settings):
    c = client_factory(None)
    for path in ("assets/dashboard", "tours", "articles/dashboard", "destinations/dashboard"):
        assert c.get(f"/api/v1/help/{path}").status_code == 401, path


# --- Inactive users and request limits ---------------------------------------- #
_HELP_GETS = (
    "", "/articles/dashboard", "/articles/audit-log", "/destinations/leave", "/destinations/audit-log", "/tours",
    "/assets/dashboard", "/assets/audit-log",
)
_HELP_POSTS = (
    ("/search", {"query": "audit log"}),
    ("/assistant", {"query": "How do I place a legal hold?"}),
    ("/assistant", {"query": "Show me", "previous_article_id": "audit-log"}),
    ("/assistant/suggestions", {"context_feature_ids": ["audit-log"]}),
)


@pytest.fixture
def signed_in(client_factory, seeded):
    """Uses the app's real sign-in code (the dev path), which client_factory normally replaces."""
    settings = _SETTINGS.model_copy(update={"environment": "dev"})
    app.dependency_overrides[get_settings] = lambda: settings
    c = client_factory(None)

    def call(key: str, method: str, path: str, body=None):
        headers = {"X-Dev-User-Email": seeded["users"][key].email}
        return c.request(method, f"/api/v1/help{path}", json=body, headers=headers)

    yield call
    app.dependency_overrides.pop(get_settings, None)


@pytest.mark.parametrize("key", ["admin", "client_user_a"])
def test_a_deactivated_user_loses_every_kind_of_help_immediately(signed_in, seeded, key):
    user, db = seeded["users"][key], seeded["db"]
    before = signed_in(key, "GET", "").json()["access"]
    assert signed_in(key, "GET", "/articles/dashboard").status_code == 200

    user.is_active = False
    db.commit()
    refused = [signed_in(key, "GET", path) for path in _HELP_GETS]
    refused += [signed_in(key, "POST", path, body) for path, body in _HELP_POSTS]
    for response in refused:
        assert response.status_code == 401, response.request.url
        # Only the standard refusal: no guide, search, tour, image or destination content.
        assert response.json() == {
            "detail": {"error_code": "account_deactivated", "message": "Account is deactivated"}
        }

    user.is_active = True
    db.commit()
    assert signed_in(key, "GET", "").json()["access"] == before


def test_too_many_questions_are_refused_before_help_runs(client_factory, real_settings, monkeypatch):
    from app.api.v1 import help as help_api
    from app.help_centre import throttle

    monkeypatch.setattr(throttle, "_WINDOW", throttle.RequestWindow(limit=2))
    c = client_factory("client_user_a")
    ask = lambda: c.post("/api/v1/help/assistant", json={"query": "leave"})  # noqa: E731
    assert [ask().status_code, ask().status_code] == [200, 200]

    def must_not_run(*_args):
        raise AssertionError("Help was built for a refused request")

    with monkeypatch.context() as patch:
        patch.setattr(help_api._ViewCache, "get", must_not_run)
        refused = ask()
    assert refused.status_code == 429 and int(refused.headers["Retry-After"]) >= 1
    assert "leave" not in refused.text
    # Search shares the limit. Reading guides, other people and other endpoints are not affected.
    assert c.post("/api/v1/help/search", json={"query": "leave"}).status_code == 429
    assert c.get("/api/v1/help/articles/dashboard").status_code == 200
    assert c.get("/api/v1/me").status_code == 200
    other = client_factory("diji_cs_ab")
    assert other.post("/api/v1/help/assistant", json={"query": "leave"}).status_code == 200


def test_view_as_shares_the_signed_in_persons_limit(client_factory, seeded, real_settings, monkeypatch):
    from app.help_centre import throttle

    monkeypatch.setattr(throttle, "_WINDOW", throttle.RequestWindow(limit=1))
    c = client_factory("admin")
    _, headers = _start_view_as(c, seeded)
    body = {"query": "leave"}
    assert c.post("/api/v1/help/search", json=body).status_code == 200
    assert c.post("/api/v1/help/search", json=body, headers=headers).status_code == 429
