"""
Builds one viewer's authorized view of the catalogue.

Everything user-visible (navigation, articles, search, assistant answers,
figures and destinations) is derived from the single HelpView returned here,
so a restricted block can never be indexed, counted, linked or quoted.
"""
import hashlib
import json
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from app.core.config import Settings
from app.help_centre.features import FEATURES
from app.help_centre.types import Article, Feature
from app.services.content_applicability import Applicability, applies, env_key
from app.services.permissions import PermissionSet
from app.services.scope import Scope


@dataclass(frozen=True)
class Viewer:
    """The EFFECTIVE (View-As-aware) identity's access. Never the real actor's."""

    scope: Scope
    permissions: PermissionSet
    client_services: Mapping[str, list[uuid.UUID]]
    settings: Settings

    def can_see(self, rule: Applicability) -> bool:
        return applies(
            rule,
            scope=self.scope,
            permissions=self.permissions,
            client_services=self.client_services,
            settings=self.settings,
        )


@dataclass(frozen=True)
class HelpView:
    articles: dict[str, Article]
    features: dict[str, Feature]
    figure_ids: frozenset[str]


def build_view(
    viewer: Viewer, articles: Iterable[Article], features: Iterable[Feature] = FEATURES
) -> HelpView:
    visible_features = {f.id: f for f in features if viewer.can_see(f.applies)}

    filtered: dict[str, Article] = {}
    for article in articles:
        if not viewer.can_see(article.applies):
            continue
        blocks = tuple(b for b in article.blocks if viewer.can_see(b.applies))
        if not blocks:
            continue
        filtered[article.id] = replace(
            article,
            blocks=blocks,
            feature_ids=tuple(f for f in article.feature_ids if f in visible_features),
        )

    # Second pass: related links may only point at articles that survived.
    visible = {
        key: replace(a, related=tuple(r for r in a.related if r in filtered)) for key, a in filtered.items()
    }
    figures = frozenset(b.figure_id for a in visible.values() for b in a.blocks if b.figure_id)
    return HelpView(articles=visible, features=visible_features, figure_ids=figures)


def access_fingerprint(viewer: Viewer) -> str:
    """
    Opaque change detector for the browser and the index cache key.

    It covers every per-viewer input Applicability can read (feature flags are
    fixed for the life of the process), and is NEVER used to authorize anything.
    """
    scope = viewer.scope
    state = {
        "user": str(scope.user_id),
        "admin": scope.is_portal_admin,
        "unrestricted": scope.unrestricted,
        "bp": scope.derived_business_partner,
        "relationships": sorted(
            f"{r.client_id}:{r.assignment_type}:{r.manager_scope}" for r in scope.client_relationships
        ),
        "clients": sorted(str(c) for c in scope.visible_client_ids),
        "permissions": sorted(viewer.permissions.permissions),
        "roles": sorted(viewer.permissions.roles),
        "services": {k: sorted(str(c) for c in v) for k, v in sorted(viewer.client_services.items())},
        "env": env_key(viewer.settings),
        "version": viewer.settings.app_version,
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()[:32]
