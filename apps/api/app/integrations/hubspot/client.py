"""
Minimal server-side HubSpot CRM client for merchandise tickets (v2.17.0).

Two operations only:
- create_ticket()       POST /crm/v3/objects/tickets
- find_ticket_by_reference()  POST /crm/v3/objects/tickets/search

Every failure is classified, because the safe response differs:
- HubSpotDefiniteFailure  - HubSpot certainly did NOT create a ticket (the
  connection was never established, or HubSpot answered 4xx/429). Safe to
  let the user retry.
- HubSpotAmbiguousOutcome - the request may have reached HubSpot and a ticket
  may exist (read timeout, 5xx, connection dropped mid-exchange). Must NOT be
  retried blindly; app/services/merchandise.py reconciles it instead.

Never logs or raises the token, request headers or response bodies; messages
are short, sanitised and safe to persist on the request row.
"""
import logging
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


class HubSpotError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class HubSpotDefiniteFailure(HubSpotError):
    """No ticket was created."""


class HubSpotAmbiguousOutcome(HubSpotError):
    """A ticket may or may not have been created."""


@dataclass(frozen=True)
class TicketDraft:
    reference: str
    subject: str
    content: str


class TicketTransport(Protocol):
    name: str

    def create_ticket(self, draft: TicketDraft) -> str | None:
        """Ticket id, or None when ticket creation is disabled (null transport)."""
        ...

    def find_ticket_by_reference(self, reference: str) -> str | None:
        ...


class NullTicketTransport:
    """HUBSPOT_TRANSPORT=null: never makes an HTTP call."""

    name = "null"

    def create_ticket(self, draft: TicketDraft) -> str | None:
        return None

    def find_ticket_by_reference(self, reference: str) -> str | None:
        return None


class HubSpotTicketTransport:
    name = "hubspot"

    def __init__(self, settings: Settings, *, http: httpx.Client | None = None) -> None:
        self._settings = settings
        self._http = http or httpx.Client(
            base_url=settings.hubspot_api_base_url.rstrip("/"),
            timeout=httpx.Timeout(settings.hubspot_timeout_seconds),
        )

    def _headers(self) -> dict[str, str]:
        token = self._settings.hubspot_access_token.get_secret_value()
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def _post(self, path: str, payload: dict) -> httpx.Response:
        try:
            return self._http.post(path, json=payload, headers=self._headers())
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # The connection was never established: nothing reached HubSpot.
            raise HubSpotDefiniteFailure("connect_failed", "Could not connect to HubSpot.") from exc
        except httpx.TimeoutException as exc:
            raise HubSpotAmbiguousOutcome("timeout", "HubSpot did not respond in time.") from exc
        except httpx.TransportError as exc:
            raise HubSpotAmbiguousOutcome("transport_error", "The connection to HubSpot was interrupted.") from exc

    @staticmethod
    def _classify(resp: httpx.Response, action: str) -> None:
        status = resp.status_code
        correlation = resp.headers.get("x-hubspot-correlation-id", "")
        if status >= 500:
            logger.warning("hubspot %s: HTTP %s (correlation %s)", action, status, correlation)
            raise HubSpotAmbiguousOutcome(f"http_{status}", f"HubSpot returned an error ({status}).")
        if status >= 400:
            logger.warning("hubspot %s: HTTP %s (correlation %s)", action, status, correlation)
            raise HubSpotDefiniteFailure(f"http_{status}", f"HubSpot rejected the request ({status}).")

    def create_ticket(self, draft: TicketDraft) -> str | None:
        s = self._settings
        properties = {
            "subject": draft.subject,
            "content": draft.content,
            "hs_pipeline": s.hubspot_ticket_pipeline_id,
            "hs_pipeline_stage": s.hubspot_ticket_stage_id,
        }
        if s.hubspot_ticket_owner_id:
            properties["hubspot_owner_id"] = s.hubspot_ticket_owner_id
        if s.hubspot_request_reference_property:
            properties[s.hubspot_request_reference_property] = draft.reference
        resp = self._post("/crm/v3/objects/tickets", {"properties": properties})
        self._classify(resp, "create_ticket")
        try:
            ticket_id = str(resp.json()["id"])
        except (ValueError, KeyError, TypeError) as exc:
            # 2xx but unreadable: a ticket very likely exists - never retry blindly.
            raise HubSpotAmbiguousOutcome("bad_response", "HubSpot's response could not be read.") from exc
        logger.info("hubspot create_ticket ok: %s -> ticket %s", draft.reference, ticket_id)
        return ticket_id

    def find_ticket_by_reference(self, reference: str) -> str | None:
        prop = self._settings.hubspot_request_reference_property
        filters = (
            [{"propertyName": prop, "operator": "EQ", "value": reference}]
            if prop
            else [{"propertyName": "subject", "operator": "CONTAINS_TOKEN", "value": reference}]
        )
        resp = self._post(
            "/crm/v3/objects/tickets/search",
            {"filterGroups": [{"filters": filters}], "properties": ["subject"], "limit": 1},
        )
        self._classify(resp, "search_ticket")
        try:
            results = resp.json().get("results") or []
        except ValueError:
            return None
        return str(results[0]["id"]) if results else None


def get_ticket_transport(settings: Settings) -> TicketTransport:
    if settings.hubspot_transport == "hubspot":
        return HubSpotTicketTransport(settings)
    return NullTicketTransport()
