"""
Help Centre endpoints: content is filtered by the EFFECTIVE identity before it
is indexed or returned. Marker text proves restricted content never leaks.
"""
import logging
from dataclasses import replace

import pytest

from app.core.config import Settings, get_settings
from app.help_centre import catalogue, figures
from app.help_centre.assistant import FALLBACK
from app.help_centre.features import FEATURES
from app.help_centre.types import Article, Block
from app.main import app
from app.models.rbac import (
    PERM_ACCESS_USERS_MANAGE,
    PERM_ACCESS_USERS_VIEW,
    ROLE_PORTAL_ADMINISTRATOR,
    UserPermissionGrant,
)
from app.services.content_applicability import Applicability, applies
from app.services.permissions import PermissionSet
from app.services.scope import Scope

VIEW_MARKER = "zebrafinch"
MANAGE_MARKER = "quokkaberry"

_ARTICLES = (
    Article(
        id="open-guide", title="Open guide", summary="For everyone.", category="getting-started",
        answer="Anyone can read this.", feature_ids=("dashboard", "users"), related=("users-guide",),
        questions=("How do I use the open guide?",),
        blocks=(Block("body", "text", paragraphs=("Anyone can read this.",)),),
    ),
    Article(
        id="users-guide", title="Managing people", summary="Users tab.", category="management-access",
        answer="Use the Users tab.", feature_ids=("users",),
        applies=Applicability(any_permissions=(PERM_ACCESS_USERS_VIEW, PERM_ACCESS_USERS_MANAGE)),
        questions=("How do I manage people?",),
        blocks=(
            Block("view", "text", paragraphs=(f"Viewing {VIEW_MARKER}.",)),
            Block(
                "manage", "steps", steps=(f"Change {MANAGE_MARKER}.",),
                applies=Applicability(all_permissions=(PERM_ACCESS_USERS_MANAGE,)),
            ),
        ),
    ),
)


@pytest.fixture(autouse=True)
def help_setup(monkeypatch):
    monkeypatch.setattr(catalogue, "ARTICLES", _ARTICLES)
    holder = {"settings": Settings(environment="test", app_version="2.26.0", hubspot_transport="null")}
    app.dependency_overrides[get_settings] = lambda: holder["settings"]
    yield holder
    app.dependency_overrides.pop(get_settings, None)


def _grant(seeded, user_key, key):
    grant = UserPermissionGrant(user_id=seeded["users"][user_key].id, permission_key=key, reason="test")
    seeded["db"].add(grant)
    seeded["db"].commit()
    return grant


def _everything(client, headers=None) -> str:
    """All help output one caller can obtain, as text."""
    h = headers or {}
    responses = [
        client.get("/api/v1/help", headers=h),
        client.get("/api/v1/help/articles/open-guide", headers=h),
        client.get("/api/v1/help/articles/users-guide", headers=h),
        client.post("/api/v1/help/assistant/suggestions", json={"context_feature_ids": ["users"]}, headers=h),
    ]
    for query in (VIEW_MARKER, MANAGE_MARKER, "How do I manage people?", "take me to users"):
        responses.append(client.post("/api/v1/help/search", json={"query": query}, headers=h))
        responses.append(
            client.post(
                "/api/v1/help/assistant",
                json={"query": query, "context_feature_ids": ["users"], "previous_article_id": "users-guide"},
                headers=h,
            )
        )
    responses.append(
        client.post(
            "/api/v1/help/assistant",
            json={"query": "tell me more", "previous_article_id": "users-guide"},
            headers=h,
        )
    )
    assert all(r.status_code in (200, 404) for r in responses)
    return " ".join(r.text for r in responses)


def _view_as(admin, user_id):
    r = admin.post("/api/v1/admin/view-as", json={"target_user_id": str(user_id), "reason": "QA"})
    assert r.status_code == 201, r.text
    return r.json()["id"], {"X-View-As-Session": r.json()["session_key"]}


def test_signed_out_callers_are_rejected_everywhere(client_factory):
    c = client_factory(None)
    for path in ("", "/articles/open-guide", "/destinations/dashboard"):
        assert c.get(f"/api/v1/help{path}").status_code == 401
    for path in ("/search", "/assistant"):
        assert c.post(f"/api/v1/help{path}", json={"query": "hi"}).status_code == 401
    assert c.post("/api/v1/help/assistant/suggestions", json={}).status_code == 401


@pytest.mark.parametrize(
    "user_key",
    ["client_user_a", "manager_wide_a", "manager_team_b", "diji_cs_ab", "diji_bp", "no_relationship"],
)
def test_ordinary_users_receive_nothing_restricted(client_factory, user_key):
    c = client_factory(user_key)
    text = _everything(c)
    for secret in (VIEW_MARKER, MANAGE_MARKER, "Managing people", "users-guide", "/admin"):
        assert secret not in text
    assert "Anyone can read this." in text
    assert c.get("/api/v1/help/destinations/users").status_code == 404


def test_a_missing_article_and_a_restricted_one_look_identical(client_factory):
    c = client_factory("client_user_a")
    restricted = c.get("/api/v1/help/articles/users-guide")
    missing = c.get("/api/v1/help/articles/no-such-article")
    assert (restricted.status_code, restricted.json()) == (missing.status_code, missing.json()) == (
        404, {"detail": "Not found"},
    )


def test_view_permission_gets_the_article_without_manage_instructions(client_factory, seeded):
    _grant(seeded, "client_user_a", PERM_ACCESS_USERS_VIEW)
    text = _everything(client_factory("client_user_a"))
    assert VIEW_MARKER in text
    assert MANAGE_MARKER not in text


def test_manage_permission_and_portal_admin_get_the_manage_block(client_factory, seeded):
    assert MANAGE_MARKER in _everything(client_factory("admin"))
    _grant(seeded, "client_user_a", PERM_ACCESS_USERS_MANAGE)
    assert MANAGE_MARKER in _everything(client_factory("client_user_a"))


def test_revoking_permission_takes_effect_on_the_next_request(client_factory, seeded):
    c = client_factory("client_user_a")
    grant = _grant(seeded, "client_user_a", PERM_ACCESS_USERS_VIEW)
    before = c.get("/api/v1/help").json()["access"]
    assert VIEW_MARKER in _everything(c)
    assert c.get("/api/v1/help/destinations/users").status_code == 200

    seeded["db"].delete(grant)
    seeded["db"].commit()
    assert VIEW_MARKER not in _everything(c)
    assert c.get("/api/v1/help/destinations/users").status_code == 404
    assert c.get("/api/v1/help").json()["access"] != before


def test_view_as_uses_the_target_and_returns_to_the_admin_afterwards(client_factory, seeded):
    admin = client_factory("admin")
    own = admin.get("/api/v1/help").json()["access"]
    session_id, headers = _view_as(admin, seeded["users"]["client_user_a"].id)

    text = _everything(admin, headers)  # the read-only POST routes also work here
    assert VIEW_MARKER not in text and MANAGE_MARKER not in text
    assert admin.get("/api/v1/help/destinations/users", headers=headers).status_code == 404
    assert admin.get("/api/v1/help", headers=headers).json()["access"] != own

    assert admin.delete(f"/api/v1/admin/view-as/{session_id}", headers=headers).status_code == 204
    assert admin.get("/api/v1/help", headers=headers).json()["access"] == own


def test_each_destination_matches_the_listed_features(client_factory):
    for user_key in ("admin", "client_user_a", "diji_cs_ab"):
        c = client_factory(user_key)
        listed = {f["id"] for f in c.get("/api/v1/help").json()["features"]}
        for feature in FEATURES:
            r = c.get(f"/api/v1/help/destinations/{feature.id}")
            assert (r.status_code == 200) == (feature.id in listed), (user_key, feature.id)


def test_services_follow_client_service_eligibility(client_factory):
    def features(user_key):
        return {f["id"] for f in client_factory(user_key).get("/api/v1/help").json()["features"]}

    assert {"brochures", "merchandise", "my-requests"} <= features("client_user_a")
    diji_cs = features("diji_cs_ab")
    assert "brochures" in diji_cs and "merchandise" not in diji_cs
    assert not {"brochures", "merchandise", "client-services"} & features("admin")


@pytest.mark.parametrize(
    ("environment", "visible"), [("azure-dev", True), ("uat", True), ("prod", False)]
)
def test_delivery_controls_is_never_offered_in_production(client_factory, help_setup, environment, visible):
    # Copied so no environment-specific configuration is needed or used.
    help_setup["settings"] = help_setup["settings"].model_copy(update={"environment": environment})
    r = client_factory("admin").get("/api/v1/help/destinations/delivery-controls")
    assert (r.status_code == 200) is visible


def test_restricted_and_unsupported_questions_are_indistinguishable(client_factory):
    c = client_factory("client_user_a")
    replies = [
        c.post("/api/v1/help/assistant", json={"query": q}).json()
        for q in ("How do I manage people?", "What is the capital of France?")
    ]
    assert replies[0] == replies[1]
    assert replies[0]["text"] == FALLBACK


def test_questions_are_never_echoed_or_logged(client_factory, caplog):
    secret = "confidentialphrase"
    c = client_factory("client_user_a")
    with caplog.at_level(logging.DEBUG):
        rejected = [
            c.post("/api/v1/help/search", json={"query": secret * 40}),
            c.post("/api/v1/help/assistant", json={"query": {"nested": secret}}),
            c.post("/api/v1/help/assistant", json={"query": "hi", "previous_article_id": secret.upper()}),
            c.post(
                "/api/v1/help/search",
                content=f'{{"query": "{secret}',
                headers={"Content-Type": "application/json"},
            ),
        ]
        accepted = c.post("/api/v1/help/assistant", json={"query": secret})
    assert [r.status_code for r in rejected] == [422] * 4
    assert accepted.status_code == 200
    for r in (*rejected, accepted):
        assert secret not in r.text.lower()
    assert secret not in caplog.text.lower()


def test_blank_questions_are_rejected_and_responses_are_not_cached(client_factory):
    c = client_factory("client_user_a")
    assert c.post("/api/v1/help/search", json={"query": "   "}).status_code == 422
    assert c.get("/api/v1/help").headers["cache-control"] == "private, no-store"


def test_admin_role_rule_covers_role_only_admins_but_not_user_managers(seeded):
    """Matches _require_actor_is_portal_administrator, not the legacy flag."""
    rule = Applicability(roles=(ROLE_PORTAL_ADMINISTRATOR,))
    scope = Scope(user_id=seeded["users"]["no_relationship"].id, is_portal_admin=False)

    def visible(permissions):
        return applies(
            rule, scope=scope, permissions=permissions, client_services={}, settings=Settings(environment="test")
        )

    assert visible(PermissionSet(roles=frozenset({ROLE_PORTAL_ADMINISTRATOR})))
    assert not visible(PermissionSet(permissions=frozenset({PERM_ACCESS_USERS_MANAGE})))


# --------------------------------------------------------------------------- #
# Guided tours                                                                #
# --------------------------------------------------------------------------- #
def _tours(client, headers=None) -> dict[str, dict]:
    r = client.get("/api/v1/help/tours", headers=headers or {})
    assert r.status_code == 200, r.text
    return {t["tour_id"]: t for t in r.json()["tours"]}


def test_tours_require_sign_in(client_factory):
    assert client_factory(None).get("/api/v1/help/tours").status_code == 401


@pytest.mark.parametrize(
    ("user_key", "onboarding"),
    [
        ("client_user_a", {"onboarding-client-user"}),
        ("manager_wide_a", {"onboarding-client-manager"}),
        ("diji_cs_ab", {"onboarding-diji-cs"}),
        ("no_relationship", set()),
    ],
)
def test_ordinary_users_receive_no_management_tour_text(client_factory, user_key, onboarding):
    c = client_factory(user_key)
    tours = _tours(c)
    assert set(tours) == onboarding | {"release-2.14.0-product-tours-help"}
    text = c.get("/api/v1/help/tours").text
    for secret in ("/admin", "Access Lookup", "Entra", "Team Assignments", "Team-scoped"):
        assert secret not in text


def test_tour_steps_are_removed_by_permission(client_factory, seeded):
    _grant(seeded, "client_user_a", "team_assignments.view")
    tour = _tours(client_factory("client_user_a"))["release-2.10.0-team-visibility"]
    assert [s["id"] for s in tour["steps"]] == ["intro", "team-assignments"]


def test_learn_more_is_removed_when_the_article_is_not_available(client_factory):
    # This file's catalogue has none of the real articles, so no link may survive.
    assert all(
        s["article_id"] == "" for t in _tours(client_factory("admin")).values() for s in t["steps"]
    )


def test_tours_follow_the_view_as_target(client_factory, seeded):
    admin = client_factory("admin")
    assert "onboarding-portal-admin" in _tours(admin)
    _session_id, headers = _view_as(admin, seeded["users"]["client_user_a"].id)
    assert set(_tours(admin, headers)) == {"onboarding-client-user", "release-2.14.0-product-tours-help"}


# --------------------------------------------------------------------------- #
# Protected screenshots                                                       #
# --------------------------------------------------------------------------- #
PNG = b"\x89PNG\r\n\x1a\n-test-image"


@pytest.fixture()
def images(monkeypatch, tmp_path):
    """One image everyone may see, one behind a manage-only block, and one no article uses."""
    monkeypatch.setattr(figures, "ASSETS_DIR", tmp_path)
    ids = ("open-image", "manage-image", "unused-image")
    for figure_id in ids:
        (tmp_path / f"{figure_id}.png").write_bytes(PNG)
    callout = figures.Callout(1, "A button", 1, 2, 3, 4)
    monkeypatch.setattr(
        figures,
        "FIGURES",
        {i: figures.Figure(i, f"alt {i}", f"caption {i}", 10, 10, "", "secretrole", (callout,)) for i in ids},
    )
    manage_only = Applicability(all_permissions=(PERM_ACCESS_USERS_MANAGE,))
    open_guide, users_guide = _ARTICLES
    monkeypatch.setattr(
        catalogue,
        "ARTICLES",
        (
            replace(open_guide, blocks=(*open_guide.blocks, Block("pic", "figure", figure_id="open-image"))),
            replace(
                users_guide,
                blocks=(
                    *users_guide.blocks,
                    Block("pic", "figure", figure_id="manage-image", applies=manage_only),
                ),
            ),
        ),
    )


def _asset(client, figure_id, headers=None):
    return client.get(f"/api/v1/help/assets/{figure_id}", headers=headers or {})


def test_an_image_needs_sign_in_and_a_visible_block(client_factory, seeded, images):
    assert _asset(client_factory(None), "open-image").status_code == 401
    c = client_factory("client_user_a")
    ok = _asset(c, "open-image")
    assert (ok.status_code, ok.content) == (200, PNG)
    assert ok.headers["content-type"] == "image/png"
    assert ok.headers["cache-control"] == "private, no-store"

    # View permission opens the article, but the image is in its manage-only block.
    _grant(seeded, "client_user_a", PERM_ACCESS_USERS_VIEW)
    assert c.get("/api/v1/help/articles/users-guide").status_code == 200
    assert _asset(c, "manage-image").status_code == 404
    assert "manage-image" not in _everything(c)
    grant = _grant(seeded, "client_user_a", PERM_ACCESS_USERS_MANAGE)
    assert _asset(c, "manage-image").status_code == 200
    seeded["db"].delete(grant)
    seeded["db"].commit()
    assert _asset(c, "manage-image").status_code == 404


def test_restricted_unused_and_unknown_images_look_identical(client_factory, images):
    c = client_factory("client_user_a")
    replies = [_asset(c, i) for i in ("manage-image", "unused-image", "no-such-image")]
    assert {(r.status_code, r.text) for r in replies} == {(404, replies[0].text)}
    for bad in ("..%2Fmanifest", "manifest.json", "..", "%2Fetc%2Fpasswd"):
        # Some clients resolve ".." before sending, so check the content, not
        # just the status: no image and no manifest, whatever is requested.
        r = _asset(c, bad)
        assert not r.headers["content-type"].startswith("image/")
        assert PNG not in r.content and "secretrole" not in r.text


def test_images_follow_the_view_as_target(client_factory, seeded, images):
    admin = client_factory("admin")
    assert _asset(admin, "manage-image").status_code == 200
    _session_id, headers = _view_as(admin, seeded["users"]["client_user_a"].id)
    assert _asset(admin, "manage-image", headers).status_code == 404
    assert _asset(admin, "open-image", headers).status_code == 200


def test_image_details_exclude_the_capture_role_and_checksum(client_factory, images):
    r = client_factory("client_user_a").get("/api/v1/help/articles/open-guide")
    figure = next(b["figure"] for b in r.json()["blocks"] if b["figure"])
    assert set(figure) == {"id", "alt", "caption", "width", "height", "callouts"}
    assert "secretrole" not in r.text


def test_a_restricted_tour_id_is_never_returned(client_factory, monkeypatch):
    """The customer can read this guide, but the tour is only for Management."""
    restricted = "release-2.10.0-team-visibility"
    everyone = "release-2.14.0-product-tours-help"
    guide = replace(_ARTICLES[0], tour_ids=(restricted, everyone))
    monkeypatch.setattr(catalogue, "ARTICLES", (guide,))
    for user, expected in (("client_user_a", [everyone]), ("admin", [restricted, everyone])):
        c = client_factory(user)
        page = c.get("/api/v1/help/articles/open-guide").json()
        answer = c.post("/api/v1/help/assistant", json={"query": "How do I use the open guide?"}).json()
        assert page["tour_ids"] == expected, user
        assert answer["tour_ids"] == expected, user
