"""Pure unit tests for app.whats_new.service and the catalogue's integrity (2.22.0)."""

import re
import uuid
from datetime import UTC, date, datetime

from app.core.config import Settings
from app.services.permissions import PermissionSet
from app.services.scope import ClientRelationship, Scope
from app.whats_new.catalogue import NOTIFICATION_BASELINE_VERSION, RELEASES
from app.whats_new.service import applies, visible_releases
from app.whats_new.types import Applicability, Feature, Release

CLIENT_A = uuid.uuid4()
CLIENT_B = uuid.uuid4()


def _scope(*, client_ids=(), types=("CLIENT_USER",), admin=False) -> Scope:
    return Scope(
        user_id=uuid.uuid4(),
        is_portal_admin=admin,
        client_relationships=[
            ClientRelationship(client_id=c, assignment_type=t, manager_scope=None)
            for c in client_ids
            for t in types
        ],
        visible_client_ids=set(client_ids),
    )


def _perms(*keys) -> PermissionSet:
    return PermissionSet(permissions=frozenset(keys))


def _settings(**kw) -> Settings:
    # Built as "test" then copied: a validated uat/prod Settings needs real Entra/SQL configuration.
    env = kw.pop("environment", "test")
    base = Settings(**{"environment": "test", "app_version": "9.0.0", "hubspot_transport": "null", **kw})
    return base.model_copy(update={"environment": env})


def _rel(version, *features, on=None, status="published") -> Release:
    return Release(
        version=version, title=version, summary="", available_on=on or {}, features=features, status=status
    )


def _f(fid, **applies_kw) -> Feature:
    return Feature(
        id=fid, title=fid, description="", category="help", icon="x", applies=Applicability(**applies_kw)
    )


def test_any_all_and_assignment_rules():
    s = _settings()
    scope = _scope(client_ids=[CLIENT_A])
    kw = {"scope": scope, "client_services": {}, "settings": s}
    assert applies(Applicability(any_permissions=("a", "b")), permissions=_perms("b"), **kw)
    assert not applies(Applicability(all_permissions=("a", "b")), permissions=_perms("b"), **kw)
    assert applies(Applicability(assignment_types=("CLIENT_USER",)), permissions=_perms(), **kw)
    assert not applies(Applicability(assignment_types=("DIJI_CS",)), permissions=_perms(), **kw)
    assert not applies(Applicability(is_portal_admin=True), permissions=_perms(), **kw)


def test_client_services_rule_needs_an_eligible_client():
    s = _settings()
    rule = Applicability(client_services=("merchandise",))
    base = {"scope": _scope(), "permissions": _perms(), "settings": s}
    assert not applies(rule, client_services={}, **base)
    assert not applies(rule, client_services={"merchandise": []}, **base)
    assert applies(rule, client_services={"merchandise": [CLIENT_A]}, **base)


def test_client_scoped_announcement_only_reaches_that_clients_users():
    rule = Applicability(client_ids=frozenset({str(CLIENT_A)}))
    kw = {"permissions": _perms(), "client_services": {}, "settings": _settings()}
    assert applies(rule, scope=_scope(client_ids=[CLIENT_A]), **kw)
    assert not applies(rule, scope=_scope(client_ids=[CLIENT_B]), **kw)
    assert applies(rule, scope=_scope(admin=True), **kw)


def test_settings_flag_rule():
    rule = Applicability(requires_settings=("merchandise_requests_enabled",))
    kw = {"scope": _scope(), "permissions": _perms(), "client_services": {}}
    assert applies(rule, settings=_settings(merchandise_requests_enabled=True), **kw)
    assert not applies(rule, settings=_settings(merchandise_requests_enabled=False), **kw)


def test_drafts_only_show_locally():
    releases = [_rel("1.0.0", _f("draft-f"), status="draft"), _rel("0.9.0", _f("pub"))]
    common = {
        "scope": _scope(),
        "permissions": _perms(),
        "client_services": {},
        "now": datetime.now(UTC),
        "releases": releases,
    }
    local = visible_releases(settings=_settings(environment="test"), **common)
    assert [r.release.version for r in local] == ["1.0.0", "0.9.0"]
    for env in ("azure-dev", "uat", "prod"):
        assert [r.release.version for r in visible_releases(settings=_settings(environment=env), **common)] == [
            "0.9.0"
        ]


def test_featured_is_the_newest_release_this_viewer_can_see():
    releases = [_rel("9.0.0", _f("admin-only", is_portal_admin=True)), _rel("8.0.0", _f("everyone"))]
    common = {
        "permissions": _perms(),
        "client_services": {},
        "settings": _settings(app_version="9.0.0"),
        "now": datetime.now(UTC),
        "releases": releases,
    }
    user = visible_releases(scope=_scope(), **common)
    assert [r.release.version for r in user] == ["8.0.0"]
    admin = visible_releases(scope=_scope(admin=True), **common)
    assert [r.release.version for r in admin] == ["9.0.0", "8.0.0"]


def test_only_releases_after_the_baseline_can_be_new():
    releases = [
        _rel("9.0.0", _f("after")),
        _rel(NOTIFICATION_BASELINE_VERSION, _f("at-baseline")),
        _rel("1.0.0", _f("history")),
    ]
    out = visible_releases(
        scope=_scope(),
        permissions=_perms(),
        client_services={},
        settings=_settings(),
        now=datetime.now(UTC),
        releases=releases,
    )
    flags = {vr.release.version: vr.features[0].can_be_new for vr in out}
    assert flags == {"9.0.0": True, NOTIFICATION_BASELINE_VERSION: False, "1.0.0": False}


def test_new_eligibility_never_expires_with_time():
    releases = [_rel("9.0.0", _f("after"), on={"dev": date(2026, 1, 1)}), _rel("9.1.0", _f("newer"))]
    for now in (
        datetime(2026, 1, 2, tzinfo=UTC),
        datetime(2027, 6, 1, tzinfo=UTC),
        datetime(2030, 1, 1, tzinfo=UTC),
    ):
        out = visible_releases(
            scope=_scope(),
            permissions=_perms(),
            client_services={},
            settings=_settings(),
            now=now,
            releases=releases,
        )
        assert all(vf.can_be_new for vr in out for vf in vr.features), now


def test_baseline_is_fixed_before_whats_new_and_history_is_browse_only():
    assert NOTIFICATION_BASELINE_VERSION == "2.21.0"

    def v(x):
        return tuple(int(p) for p in x.split("."))

    history = [r for r in RELEASES if v(r.version) <= v(NOTIFICATION_BASELINE_VERSION)]
    published_after = [r for r in RELEASES if v(r.version) > v(NOTIFICATION_BASELINE_VERSION)]
    assert {r.version for r in history} >= {"2.10.0", "2.15.0", "2.20.0"}
    assert {r.version for r in published_after} >= {"2.22.0", "2.24.0"}


def test_running_release_uses_release_date_setting_only_for_itself():
    releases = [_rel("2.0.0", _f("cur")), _rel("1.0.0", _f("old"))]
    out = visible_releases(
        scope=_scope(),
        permissions=_perms(),
        client_services={},
        settings=_settings(environment="uat", app_version="2.0.0", release_date="2026-12-01"),
        now=datetime.now(UTC),
        releases=releases,
    )
    assert out[0].available_on == date(2026, 12, 1)
    assert out[1].available_on is None


# --------------------------------------------------------------------------- #
# Catalogue integrity                                                          #
# --------------------------------------------------------------------------- #
def test_catalogue_ids_are_unique_and_stable_shaped():
    ids = [f.id for r in RELEASES for f in r.features]
    assert len(ids) == len(set(ids))
    for r in RELEASES:
        for f in r.features:
            assert re.fullmatch(rf"wn-{re.escape(r.version)}-[a-z0-9-]+", f.id), f.id
            assert len(f.id) <= 128


def test_catalogue_versions_are_unique_and_semver():
    versions = [r.version for r in RELEASES]
    assert len(versions) == len(set(versions))
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in versions)


def test_catalogue_settings_flags_exist():
    names = set(Settings.model_fields)
    for r in RELEASES:
        for f in r.features:
            for flag in f.applies.requires_settings:
                assert flag in names, flag


def test_catalogue_permissions_exist():
    from app.models import rbac

    known = {v for k, v in vars(rbac).items() if k.startswith("PERM_") and isinstance(v, str)}
    for r in RELEASES:
        for f in r.features:
            for key in (*f.applies.any_permissions, *f.applies.all_permissions):
                assert key in known, key


def test_catalogue_copy_has_no_internal_terms():
    banned = re.compile(
        r"azure|sql|blob|alembic|migration|endpoint|hubspot|graph api|bamboohr|key vault|/api/", re.I
    )
    for r in RELEASES:
        for text in (r.title, r.summary, *(t for f in r.features for t in (f.title, f.description))):
            assert not banned.search(text), text


def test_unknown_running_version_does_not_hide_the_catalogue():
    releases = [_rel("2.0.0", _f("a"))]
    common = {"scope": _scope(), "permissions": _perms(), "client_services": {}, "now": datetime.now(UTC)}
    assert visible_releases(settings=_settings(app_version="0.0.0"), releases=releases, **common)
    assert not visible_releases(settings=_settings(app_version="1.9.0"), releases=releases, **common)


def test_every_catalogue_category_is_a_declared_category():
    """D5: "merchandise" was used by the catalogue but missing from the Category type."""
    from typing import get_args

    from app.whats_new.catalogue import RELEASES as catalogue_releases
    from app.whats_new.types import Category

    used = {f.category for r in catalogue_releases for f in r.features}
    assert "merchandise" in used
    assert used <= set(get_args(Category))


def test_every_guide_link_exists():
    """The page hides a link the viewer cannot read, so only existence is checked here."""
    from app.help_centre.catalogue import ARTICLES
    from app.whats_new.catalogue import RELEASES as catalogue_releases

    articles = {a.id for a in ARTICLES}
    for release in catalogue_releases:
        for feature in release.features:
            if feature.doc_section_id:
                assert feature.doc_section_id in articles, feature.id


def test_each_2_26_0_announcement_links_to_its_guide():
    from app.whats_new.catalogue import RELEASES as catalogue_releases

    release = next(r for r in catalogue_releases if r.version == "2.26.0")
    assert {f.id: f.doc_section_id for f in release.features} == {
        "wn-2.26.0-help-centre": "getting-started",
        "wn-2.26.0-portal-assistant": "portal-assistant",
        "wn-2.26.0-management-workflows": "management-overview",
    }
