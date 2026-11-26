"""
Minimal server-side HubSpot CRM client for merchandise tickets (v2.17.0).

Operations:
- create_ticket()             POST /crm/v3/objects/tickets
- find_ticket_by_reference()  POST /crm/v3/objects/tickets/search
- link_records() (v2.21.0)    best-effort Contact/Company association of an
  ALREADY-CREATED ticket. Reads only to match, never creates a Contact or
  Company, and never raises: the ticket is the critical path, the links are
  a convenience a person can add in HubSpot.
- check_configuration() (v2.21.0) read-only verification of the account,
  pipeline, stage, owner and reference property for Management.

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
    # v2.25.0: runtime-configurable owner; overrides settings.hubspot_ticket_owner_id when set.
    owner_id: str | None = None


# HubSpot-defined association type ids (v4), ticket -> object.
ASSOC_TICKET_TO_CONTACT = 16
ASSOC_TICKET_TO_COMPANY = 339

# Outcomes recorded (audit only) for each link attempt.
LINK_LINKED = "linked"
LINK_NO_MATCH = "no_match"
LINK_AMBIGUOUS = "ambiguous"  # more than one candidate: never guess
LINK_NO_CONTACT = "no_contact"  # company is only derived from a matched contact
LINK_FAILED = "failed"
LINK_SKIPPED = "skipped"


@dataclass(frozen=True)
class LinkResult:
    contact: str = LINK_SKIPPED
    company: str = LINK_SKIPPED
    contact_id: str | None = None
    company_id: str | None = None

    def as_audit(self) -> dict[str, str | None]:
        return {
            "hubspot_contact": self.contact,
            "hubspot_contact_id": self.contact_id,
            "hubspot_company": self.company,
            "hubspot_company_id": self.company_id,
        }


class TicketTransport(Protocol):
    name: str

    def create_ticket(self, draft: TicketDraft) -> str | None:
        """Ticket id, or None when ticket creation is disabled (null transport)."""
        ...

    def find_ticket_by_reference(self, reference: str) -> str | None: ...

    def link_records(self, ticket_id: str, requester_email: str) -> LinkResult:
        """Best-effort association; never raises."""
        ...


class NullTicketTransport:
    """HUBSPOT_TRANSPORT=null: never makes an HTTP call."""

    name = "null"

    def create_ticket(self, draft: TicketDraft) -> str | None:
        return None

    def find_ticket_by_reference(self, reference: str) -> str | None:
        return None

    def link_records(self, ticket_id: str, requester_email: str) -> LinkResult:
        return LinkResult()


class RequesterNotAllowedTransport(NullTicketTransport):
    """v2.21.0: used instead of the live transport for a requester who is not
    on HUBSPOT_LIVE_REQUESTERS - the request is recorded only, never sent."""

    name = "null_requester_not_allowed"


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

    def _request(
        self, method: str, path: str, payload: dict | list | None = None, timeout: float | None = None
    ) -> httpx.Response:
        try:
            return self._http.request(
                method,
                path,
                json=payload,
                headers=self._headers(),
                **({"timeout": httpx.Timeout(timeout)} if timeout else {}),
            )
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise HubSpotDefiniteFailure("connect_failed", "Could not connect to HubSpot.") from exc
        except httpx.TimeoutException as exc:
            raise HubSpotAmbiguousOutcome("timeout", "HubSpot did not respond in time.") from exc
        except httpx.TransportError as exc:
            raise HubSpotAmbiguousOutcome("transport_error", "The connection to HubSpot was interrupted.") from exc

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
        # v2.25.0: draft.owner_id (runtime DB config) takes precedence over settings env var.
        effective_owner = draft.owner_id or s.hubspot_ticket_owner_id
        if effective_owner:
            properties["hubspot_owner_id"] = effective_owner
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

    # ------------------------------------------------------------------ #
    # Contact / Company association (v2.21.0)                            #
    # ------------------------------------------------------------------ #
    def link_records(self, ticket_id: str, requester_email: str) -> LinkResult:
        """
        Associate an already-created ticket with the requester's HubSpot
        Contact and that Contact's Company - only on an unambiguous match:
        exactly one Contact with the requester's verified email, and exactly
        one Company associated with that Contact. The portal client's name
        is never used to guess a Company. Nothing is ever created. Every
        failure is swallowed and reported in the result, because the ticket
        already exists and must not be retried or failed because of a link.
        """
        if not self._settings.hubspot_link_records:
            return LinkResult()
        email = (requester_email or "").strip().lower()
        if not email:
            return LinkResult(contact=LINK_NO_MATCH, company=LINK_NO_CONTACT)
        t = self._settings.hubspot_link_timeout_seconds
        try:
            resp = self._request(
                "POST",
                "/crm/v3/objects/contacts/search",
                {
                    "filterGroups": [{"filters": [{"propertyName": "email", "operator": "EQ", "value": email}]}],
                    "properties": ["email"],
                    "limit": 2,
                },
                timeout=t,
            )
            if resp.status_code != 200:
                logger.warning("hubspot link: contact search HTTP %s", resp.status_code)
                return LinkResult(contact=LINK_FAILED, company=LINK_NO_CONTACT)
            contacts = resp.json().get("results") or []
        except Exception as exc:  # noqa: BLE001 - linking must never fail a created ticket
            logger.warning("hubspot link: contact search failed (%s)", type(exc).__name__)
            return LinkResult(contact=LINK_FAILED, company=LINK_NO_CONTACT)
        if len(contacts) != 1:
            return LinkResult(contact=LINK_NO_MATCH if not contacts else LINK_AMBIGUOUS, company=LINK_NO_CONTACT)
        contact_id = str(contacts[0]["id"])

        contact_state = self._associate(ticket_id, "contacts", contact_id, ASSOC_TICKET_TO_CONTACT, t)

        company_id: str | None = None
        try:
            resp = self._request(
                "GET", f"/crm/v4/objects/contacts/{contact_id}/associations/companies?limit=3", timeout=t
            )
            if resp.status_code != 200:
                logger.warning("hubspot link: contact->company lookup HTTP %s", resp.status_code)
                company_state = LINK_FAILED
            else:
                companies = resp.json().get("results") or []
                if len(companies) == 1:
                    company_id = str(companies[0]["toObjectId"])
                    company_state = self._associate(ticket_id, "companies", company_id, ASSOC_TICKET_TO_COMPANY, t)
                else:
                    company_state = LINK_NO_MATCH if not companies else LINK_AMBIGUOUS
        except Exception as exc:  # noqa: BLE001
            logger.warning("hubspot link: contact->company lookup failed (%s)", type(exc).__name__)
            company_state = LINK_FAILED
        return LinkResult(
            contact=contact_state,
            company=company_state,
            contact_id=contact_id if contact_state == LINK_LINKED else None,
            company_id=company_id if company_state == LINK_LINKED else None,
        )

    def _associate(self, ticket_id: str, to_object: str, to_id: str, type_id: int, timeout: float) -> str:
        # PUT of a specific association is idempotent in HubSpot.
        try:
            resp = self._request(
                "PUT",
                f"/crm/v4/objects/tickets/{ticket_id}/associations/{to_object}/{to_id}",
                [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": type_id}],
                timeout=timeout,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("hubspot link: %s association failed (%s)", to_object, type(exc).__name__)
            return LINK_FAILED
        if resp.status_code >= 300:
            logger.warning("hubspot link: %s association HTTP %s", to_object, resp.status_code)
            return LINK_FAILED
        return LINK_LINKED

    # ------------------------------------------------------------------ #
    # Read-only configuration check (v2.21.0)                            #
    # ------------------------------------------------------------------ #
    def check_configuration(self) -> list[dict[str, str]]:
        return check_hubspot_configuration(self._settings, http=self._http)


def _check(name: str, status: str, detail: str) -> dict[str, str]:
    return {"check": name, "status": status, "detail": detail}


# Checks that must PASS before live ticket creation is switched on. The owner
# is optional (unassigned tickets are allowed) but must not FAIL.
READY_REQUIRED_CHECKS = ("credential", "portal", "pipeline", "stage", "reference_property")


def hubspot_ready(checks: list[dict[str, str]]) -> bool:
    by_name = {c["check"]: c["status"] for c in checks}
    return all(by_name.get(name) == "PASS" for name in READY_REQUIRED_CHECKS) and by_name.get("owner") in (
        "PASS",
        "NOT_CONFIGURED",
    )


def check_hubspot_configuration(settings: Settings, *, http: httpx.Client | None = None) -> list[dict[str, str]]:
    """
    Read-only verification for Management, using the application's own
    configured credential (never returned). GET requests only - nothing is
    created, updated or deleted. Status per check: PASS / WARN / FAIL /
    NOT_CONFIGURED; see hubspot_ready() for what must pass before go-live.
    """
    if not settings.hubspot_access_token.get_secret_value():
        return [_check("credential", "NOT_CONFIGURED", "HUBSPOT_ACCESS_TOKEN is not set.")]
    if http is not None:
        return _run_checks(settings, http)
    with httpx.Client(
        base_url=settings.hubspot_api_base_url.rstrip("/"), timeout=httpx.Timeout(settings.hubspot_timeout_seconds)
    ) as client:
        return _run_checks(settings, client)


def _run_checks(settings: Settings, client: httpx.Client) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    headers = {"Authorization": f"Bearer {settings.hubspot_access_token.get_secret_value()}"}

    def get(path: str) -> httpx.Response | None:
        # A transport error, or a 200 whose body is not JSON, is reported as
        # "no response" rather than surfacing as a server error.
        try:
            resp = client.get(path, headers=headers)
            if resp.status_code == 200:
                resp.json()
            return resp
        except (httpx.HTTPError, ValueError):
            return None

    acct = get("/account-info/v3/details")
    if acct is None or acct.status_code != 200:
        code = "no response" if acct is None else f"HTTP {acct.status_code}"
        return [_check("credential", "FAIL", f"HubSpot did not accept the credential ({code}).")]
    portal = str(acct.json().get("portalId", ""))
    results.append(_check("credential", "PASS", f"Authenticated to HubSpot portal {portal}."))
    if settings.hubspot_expected_portal_id:
        ok = portal == settings.hubspot_expected_portal_id
        results.append(
            _check(
                "portal",
                "PASS" if ok else "FAIL",
                f"Expected portal {settings.hubspot_expected_portal_id}, credential belongs to {portal}.",
            )
        )
    else:
        results.append(
            _check(
                "portal", "NOT_CONFIGURED", "Set HUBSPOT_EXPECTED_PORTAL_ID to pin the expected HubSpot account."
            )
        )

    pipe_id, stage_id = settings.hubspot_ticket_pipeline_id, settings.hubspot_ticket_stage_id
    if not pipe_id:
        results.append(_check("pipeline", "NOT_CONFIGURED", "HUBSPOT_TICKET_PIPELINE_ID is not set."))
    else:
        resp = get(f"/crm/v3/pipelines/tickets/{pipe_id}")
        if resp is None or resp.status_code != 200:
            code = "no response" if resp is None else f"HTTP {resp.status_code}"
            results.append(
                _check("pipeline", "FAIL", f"Ticket pipeline {pipe_id} not found or not readable ({code}).")
            )
            pipe = None
        else:
            pipe = resp.json()
            results.append(_check("pipeline", "PASS", f"{pipe.get('label', '').strip()} ({pipe_id})."))
        if not stage_id:
            results.append(_check("stage", "NOT_CONFIGURED", "HUBSPOT_TICKET_STAGE_ID is not set."))
        elif pipe is not None:
            stage = next((st for st in pipe.get("stages", []) if str(st.get("id")) == stage_id), None)
            if stage is None:
                results.append(_check("stage", "FAIL", f"Stage {stage_id} is not in pipeline {pipe_id}."))
            elif (stage.get("metadata") or {}).get("ticketState") == "CLOSED":
                results.append(
                    _check("stage", "FAIL", f"Stage {stage.get('label')} ({stage_id}) is a closed stage.")
                )
            else:
                results.append(_check("stage", "PASS", f"{stage.get('label', '').strip()} ({stage_id})."))

    owner_id = settings.hubspot_ticket_owner_id
    if owner_id:
        resp = get(f"/crm/v3/owners/{owner_id}")
        ok = resp is not None and resp.status_code == 200
        results.append(
            _check(
                "owner",
                "PASS" if ok else "FAIL",
                f"Owner {owner_id} {'exists' if ok else 'not found or not readable'}.",
            )
        )
    else:
        results.append(_check("owner", "NOT_CONFIGURED", "No default owner; tickets are unassigned."))

    prop = settings.hubspot_request_reference_property
    if prop:
        resp = get(f"/crm/v3/properties/tickets/{prop}")
        if resp is not None and resp.status_code == 200:
            meta = resp.json()
            if meta.get("type") != "string" or meta.get("fieldType") != "text":
                results.append(
                    _check(
                        "reference_property",
                        "FAIL",
                        f"Ticket property '{prop}' is {meta.get('type')}/{meta.get('fieldType')}, not single-line "
                        "text - the MR- reference would be rejected.",
                    )
                )
            elif meta.get("calculated") or (meta.get("modificationMetadata") or {}).get("readOnlyValue"):
                results.append(
                    _check(
                        "reference_property",
                        "FAIL",
                        f"Ticket property '{prop}' is read-only or calculated - the portal cannot set it.",
                    )
                )
            elif not meta.get("hasUniqueValue"):
                results.append(
                    _check(
                        "reference_property",
                        "WARN",
                        f"Ticket property '{prop}' exists but does NOT require unique values - tickets would be "
                        "created, but HubSpot would not block a duplicate reference. Recreate it with "
                        "'Require unique values' before the first live ticket.",
                    )
                )
            else:
                results.append(
                    _check(
                        "reference_property",
                        "PASS",
                        f"Ticket property '{prop}' exists, single-line text, unique values enforced.",
                    )
                )
        else:
            results.append(
                _check(
                    "reference_property",
                    "FAIL",
                    f"Ticket property '{prop}' does not exist - ticket creation would be rejected. Create it in "
                    "HubSpot or clear HUBSPOT_REQUEST_REFERENCE_PROPERTY.",
                )
            )
    else:
        results.append(
            _check(
                "reference_property",
                "NOT_CONFIGURED",
                "HUBSPOT_REQUEST_REFERENCE_PROPERTY is blank - reconciliation falls back to the subject and "
                "HubSpot cannot block a duplicate reference.",
            )
        )
    return results


def get_ticket_transport(settings: Settings) -> TicketTransport:
    if settings.hubspot_transport == "hubspot":
        return HubSpotTicketTransport(settings)
    return NullTicketTransport()


def list_hubspot_owners(settings: Settings, *, http: httpx.Client | None = None) -> list[dict]:
    """Return active HubSpot owners for the connected portal (read-only)."""
    token = settings.hubspot_access_token.get_secret_value()
    if not token:
        return []
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    client = http or httpx.Client(timeout=15)
    try:
        resp = client.get("https://api.hubapi.com/crm/v3/owners", headers=headers, params={"limit": 100})
        if resp.status_code != 200:
            logger.warning("hubspot owners list HTTP %s", resp.status_code)
            return []
        data = resp.json()
        return data.get("results", [])
    except Exception:
        logger.warning("hubspot owners list failed", exc_info=True)
        return []
    finally:
        if http is None:
            client.close()
