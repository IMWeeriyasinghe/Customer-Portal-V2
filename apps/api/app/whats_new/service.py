"""
Server-side What's New visibility (2.22.0).

One function, `visible_releases`, decides every visible announcement. The
featured release, release history, Show me / Learn more actions and the
unread count all come from its single result, so they can never disagree.

Inputs are the same View-As-aware objects /api/v1/me is built from - Scope,
PermissionSet and the client_services eligibility map - so an announcement
is shown exactly when the Effective Access model says the feature is
available. This is a presentation filter only: every feature endpoint
still enforces its own authorization independently.
"""
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime

from app.core.config import Settings
from app.services.permissions import PermissionSet
from app.services.scope import Scope
from app.whats_new.catalogue import NOTIFICATION_BASELINE_VERSION, RELEASES
from app.whats_new.types import Applicability, EnvKey, Feature, Release

# "New" (unread, counted in the badge) is decided by publication, never by
# elapsed time (2.24.0): an announcement in a release newer than
# NOTIFICATION_BASELINE_VERSION stays unread for a user until that user
# acknowledges it - there is no expiry window. Releases at or below the
# baseline were in the catalogue before notifications existed; they stay
# browsable but never count as unread, so existing users are not suddenly
# shown the whole history as new. Never raise the baseline to silence a
# release, and never reuse an announcement id to re-trigger one.

# Tour ids and Help section ids referenced by the catalogue live in the
# frontend definitions; apps/web/__tests__/whatsNew.catalogueSync.test.ts
# fails if one stops existing.
_DRAFT_ENVIRONMENTS = {"dev", "test"}  # local only - never azure-dev/uat/prod


@dataclass(frozen=True)
class VisibleFeature:
    feature: Feature
    can_be_new: bool


@dataclass(frozen=True)
class VisibleRelease:
    release: Release
    available_on: date | None
    features: tuple[VisibleFeature, ...]


def env_key(settings: Settings) -> EnvKey:
    if settings.environment == "uat":
        return "uat"
    if settings.environment == "prod":
        return "prod"
    return "dev"  # dev, azure-dev, test


def _version_tuple(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in v.split("."))
    except ValueError:
        return (0,)


def _parse_iso_date(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw.strip()) if raw and raw.strip() else None
    except ValueError:
        return None


def applies(
    rule: Applicability,
    *,
    scope: Scope,
    permissions: PermissionSet,
    client_services: Mapping[str, list[uuid.UUID]],
    settings: Settings,
) -> bool:
    """Every present condition must hold (AND), matching evaluateTourApplicability."""
    if rule.is_portal_admin is not None and scope.is_portal_admin != rule.is_portal_admin:
        return False
    if rule.is_business_partner is not None and scope.derived_business_partner != rule.is_business_partner:
        return False
    if rule.assignment_types:
        held = {r.assignment_type for r in scope.client_relationships}
        if not held.intersection(rule.assignment_types):
            return False
    if rule.all_permissions and not all(permissions.has(k) for k in rule.all_permissions):
        return False
    if rule.any_permissions and not any(permissions.has(k) for k in rule.any_permissions):
        return False
    if rule.client_services and not any(client_services.get(k) for k in rule.client_services):
        return False
    if rule.requires_settings and not all(bool(getattr(settings, name, False)) for name in rule.requires_settings):
        return False
    if rule.client_ids:
        if not (scope.is_portal_admin or scope.unrestricted):
            visible = {str(c) for c in scope.visible_client_ids}
            if not visible.intersection(rule.client_ids):
                return False
    return True


def _release_date(release: Release, env: EnvKey, settings: Settings) -> date | None:
    recorded = release.available_on.get(env)
    if recorded is not None:
        return recorded
    # The running release's own date, when this environment's operator set
    # RELEASE_DATE for it. Never applied to an older release.
    if release.version == settings.app_version:
        return _parse_iso_date(settings.release_date)
    return None


def visible_releases(
    *,
    scope: Scope,
    permissions: PermissionSet,
    client_services: Mapping[str, list[uuid.UUID]],
    settings: Settings,
    now: datetime,
    releases: Iterable[Release] = RELEASES,
) -> list[VisibleRelease]:
    """Releases the viewer can see, newest first, each with only its visible features."""
    env = env_key(settings)
    running = _version_tuple(settings.app_version)
    show_drafts = settings.environment in _DRAFT_ENVIRONMENTS

    out: list[VisibleRelease] = []
    for release in sorted(releases, key=lambda r: _version_tuple(r.version), reverse=True):
        if release.status == "draft" and not show_drafts:
            continue
        # Defence in depth: the catalogue ships inside the same artifact as
        # the features, but never announce a release newer than the code
        # actually running here. Only applied when the running version is
        # known - a plain local run reports "0.0.0" (no APP_VERSION and no
        # VERSION file found), and the catalogue is still the one shipped
        # with this code. Permission rules apply either way.
        if running > (0, 0, 0) and _version_tuple(release.version) > running:
            continue
        features = [
            f
            for f in release.features
            if (f.status == "published" or show_drafts)
            and applies(
                f.applies, scope=scope, permissions=permissions, client_services=client_services, settings=settings
            )
        ]
        if not features:
            continue
        out.append(
            VisibleRelease(
                release=release,
                available_on=_release_date(release, env, settings),
                features=tuple(VisibleFeature(f, can_be_new=False) for f in features),
            )
        )

    # "New" eligibility: published after the notification baseline. `now` is
    # deliberately unused for this - time passing never clears unread state.
    baseline = _version_tuple(NOTIFICATION_BASELINE_VERSION)
    result: list[VisibleRelease] = []
    for vr in out:
        can_be_new = _version_tuple(vr.release.version) > baseline
        result.append(
            VisibleRelease(
                release=vr.release,
                available_on=vr.available_on,
                features=tuple(VisibleFeature(f.feature, can_be_new=can_be_new) for f in vr.features),
            )
        )
    return result


def visible_feature_ids(releases: Iterable[VisibleRelease]) -> set[str]:
    return {vf.feature.id for vr in releases for vf in vr.features}
