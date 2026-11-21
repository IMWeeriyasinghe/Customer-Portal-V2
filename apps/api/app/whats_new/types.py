"""
Typed shape of the What's New catalogue. Pure data, no DB access.

Applicability mirrors the frontend's TourApplicability field for field
(any/all permissions, assignment types, Business Partner, Portal Admin)
plus the gates only the server can evaluate: Client Services eligibility
(the same /me.client_services rule the endpoints enforce), a Settings
feature flag, and an optional client-id allowlist that never leaves the
server.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

EnvKey = Literal["dev", "uat", "prod"]
PublicationStatus = Literal["draft", "published"]
Category = Literal["client-services", "leave", "team-access", "management", "help"]


@dataclass(frozen=True)
class Applicability:
    any_permissions: tuple[str, ...] = ()
    all_permissions: tuple[str, ...] = ()
    # CLIENT_USER / CLIENT_MANAGER / DIJI_CS - matched against the viewer's
    # ACTIVE client relationships, any-of.
    assignment_types: tuple[str, ...] = ()
    is_portal_admin: bool | None = None
    is_business_partner: bool | None = None
    # Service keys from app.services.client_services ("brochures",
    # "merchandise"): the viewer must be eligible for at least one client
    # for at least one of them. Already honours each service's Settings
    # flag and the View-As read rules.
    client_services: tuple[str, ...] = ()
    # Names of boolean Settings attributes that must all be true in the
    # running environment (feature enablement / rollout flags).
    requires_settings: tuple[str, ...] = ()
    # Server-only: the viewer must be able to see at least one of these
    # clients. Never serialized.
    client_ids: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Feature:
    # Stable forever: persisted in user_announcement_reads.announcement_id.
    id: str
    title: str
    description: str
    category: Category
    icon: str
    applies: Applicability = field(default_factory=Applicability)
    route: str | None = None
    tour_id: str | None = None
    doc_section_id: str | None = None
    status: PublicationStatus = "published"


@dataclass(frozen=True)
class Release:
    version: str
    title: str
    summary: str
    # Date the release became available in each environment, only where
    # it is recorded (docs/releases/ENVIRONMENT_RELEASES.md or a release
    # tag). A missing environment means "date not recorded" - the page
    # then shows the version without a date. Never guessed.
    available_on: dict[EnvKey, date]
    features: tuple[Feature, ...]
    status: PublicationStatus = "published"

    @property
    def id(self) -> str:
        return self.version
