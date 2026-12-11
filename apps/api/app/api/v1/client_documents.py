"""
Client Services - Brochures & Documents (v2.16.0, extended v2.26.0).

Two routers:

* `router` (/client-documents) - client-facing, read-only. View-As-aware
  (get_scope / get_permissions). Returns:
  - client_specific documents: limited to document_eligible_client_ids
  - all_clients documents: visible to any user with PERM_CLIENT_DOCUMENTS_VIEW

* `admin_router` (/admin/client-documents) - Dijital Team management, gated on
  client_documents.manage for the REAL signed-in actor (require_permission),
  with every write refused during View-As.

Content types (resource_type):
- uploaded_file: PDF stored in the private client-documents blob store. File
  bytes are only ever streamed through these endpoints; no blob or SAS URL is
  handed to a browser.
- external_link: validated HTTPS URL stored in external_url. The URL is never
  fetched by the backend; it is returned to authenticated users who may open
  it themselves. Only HTTPS is accepted; javascript:, data:, file: and other
  unsafe schemes are rejected.

Audience:
- client_specific: visible only to users with an active document-eligible
  relationship to the specific client_id.
- all_clients: visible to any authenticated user with PERM_CLIENT_DOCUMENTS_VIEW,
  regardless of client relationships. client_id is null for these resources.
  Backend enforces this — the client_id check is bypassed server-side, not
  merely suppressed in the frontend.

Security:
- Audience restrictions are enforced at the backend. A direct API request for
  an all_clients resource by an eligible user succeeds; a request for a
  client_specific resource by a user without an active eligible relationship
  returns 404 (never 403, to avoid confirming existence).
- External URLs are validated (HTTPS only, no unsafe schemes) on write. The
  backend never fetches external URLs.
- noopener/noreferrer protection is a frontend concern for link rendering;
  the backend returns the URL as a plain string.
- No blob or SAS URLs are ever exposed; uploaded files are streamed through
  authenticated endpoints only.

Failure handling (uploaded_file resources):
- upload: blob written first, then the row committed; on commit failure the
  new blob is deleted again.
- replace: new blob written under a NEW name, row updated and committed, only
  then the old blob deleted. Any failure before the commit leaves the old file
  unchanged.
- delete: soft delete committed first, then the blob removed best-effort.
"""
import hashlib
import logging
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import and_, false, func, or_, true
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_service_permissions,
    get_scope,
    require_no_active_view_as,
    require_permission,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.client import Client
from app.models.client_document import (
    AUDIENCE_ALL_CLIENTS,
    AUDIENCE_CLIENT_SPECIFIC,
    RESOURCE_TYPE_EXTERNAL_LINK,
    RESOURCE_TYPE_UPLOADED_FILE,
    ClientDocument,
)
from app.models.rbac import PERM_CLIENT_DOCUMENTS_MANAGE
from app.models.user import User
from app.schemas.client_documents import (
    AdminClientDocumentOut,
    AdminClientDocumentPage,
    ClientDocumentFiltersOut,
    ClientDocumentGroupOut,
    ClientDocumentMetadataUpdate,
    ClientDocumentOut,
    DocumentClientOption,
)
from app.services.audit import record_audit_event
from app.services.client_services import document_eligible_client_ids, documents_global_view
from app.services.content_storage import get_document_storage
from app.services.document_sniff import PDF_CONTENT_TYPE, sniff_pdf
from app.services.permissions import PermissionSet
from app.services.scope import Scope

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/client-documents", tags=["client-services"])
admin_router = APIRouter(prefix="/admin/client-documents", tags=["admin", "client-services"])

_NOT_FOUND = "Document not found"
_ADMIN_PAGE_SIZE_MAX = 100
_MAX_URL_LENGTH = 2048
_SAFE_URL_SCHEMES = frozenset({"https"})
_UNSAFE_URL_SCHEMES = frozenset({"javascript", "data", "file", "ftp", "vbscript"})

_ALL_CLIENTS_GROUP_ID = "all_clients"
_ALL_CLIENTS_GROUP_NAME = "All Clients"


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #
def _require_enabled(settings: Settings) -> None:
    if not settings.client_documents_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _content_disposition(disposition: str, filename: str) -> str:
    """RFC 6266/5987: an ASCII-safe fallback plus the exact UTF-8 name."""
    name = filename.strip() or "document.pdf"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    ascii_name = re.sub(r'[^A-Za-z0-9._ ()-]', "_", ascii_name).strip() or "document.pdf"
    return f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


def _pdf_response(doc: ClientDocument, body: bytes, disposition: str) -> Response:
    return Response(
        content=body,
        media_type=PDF_CONTENT_TYPE,
        headers={
            "Content-Disposition": _content_disposition(disposition, doc.original_filename or "document.pdf"),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox",
        },
    )


def _read_document_bytes(doc: ClientDocument, settings: Settings) -> bytes:
    if not doc.storage_object_name:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    body = get_document_storage(settings).read(doc.storage_object_name)
    if body is None:
        logger.error("client_document %s: stored object missing", doc.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    return body


async def _read_validated_pdf(file: UploadFile, settings: Settings) -> bytes:
    limit = settings.client_document_max_bytes
    body = await file.read(limit + 1)
    if len(body) > limit:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"The file exceeds the {limit // (1024 * 1024)} MB limit.",
        )
    if not body:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The file is empty.")
    if not sniff_pdf(body):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only complete PDF files are accepted.",
        )
    return body


def _validate_external_url(url: str) -> str:
    """Validate and return the URL. Only HTTPS is accepted; unsafe schemes raise 422."""
    url = (url or "").strip()
    if not url:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="An external URL is required.",
        )
    if len(url) > _MAX_URL_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"The URL is too long (maximum {_MAX_URL_LENGTH} characters).",
        )
    try:
        parsed = urlparse(url)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The URL is not valid."
        ) from None
    scheme = (parsed.scheme or "").lower()
    if scheme in _UNSAFE_URL_SCHEMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="This URL scheme is not allowed for security reasons.",
        )
    if scheme not in _SAFE_URL_SCHEMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only HTTPS URLs are accepted.",
        )
    if not parsed.netloc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The URL is not valid."
        )
    return url


def _store_new_object(body: bytes, settings: Settings) -> str:
    name = f"{uuid.uuid4().hex}.pdf"
    try:
        get_document_storage(settings).write(name, body)
    except Exception:
        logger.exception("client_document storage write failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document storage is unavailable. Nothing was saved; please try again.",
        ) from None
    return name


def _delete_object_best_effort(name: str, settings: Settings) -> bool:
    try:
        get_document_storage(settings).delete(name)
        return True
    except Exception:
        logger.exception("client_document storage cleanup failed for object %s", name)
        return False


def _record_cleanup_failure(db: Session, actor_id: uuid.UUID, doc: ClientDocument, object_name: str) -> None:
    record_audit_event(
        db, actor_user_id=actor_id, action="client_document.storage_cleanup_failed",
        correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
        details={"client_id": str(doc.client_id) if doc.client_id else None, "unreferenced_object": object_name},
    )


def _clean_title(value: str) -> str:
    title = (value or "").strip()
    if not title:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A document name is required."
        )
    if len(title) > 200:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The document name is too long."
        )
    return title


def _clean_description(value: str | None) -> str | None:
    desc = (value or "").strip()
    if len(desc) > 1000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The description is too long."
        )
    return desc or None


def _labels(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    real = {i for i in ids if i is not None}
    if not real:
        return {}
    rows = db.query(User.id, User.display_name, User.email).filter(User.id.in_(real)).all()
    return {r.id: (r.display_name or r.email) for r in rows}


def _admin_out(db: Session, docs: list[ClientDocument]) -> list[AdminClientDocumentOut]:
    client_ids = {d.client_id for d in docs if d.client_id is not None}
    client_names: dict[uuid.UUID, str] = dict(
        db.query(Client.id, Client.name).filter(Client.id.in_(client_ids)).all()
    ) if client_ids else {}
    labels = _labels(db, {d.uploaded_by_user_id for d in docs} | {d.updated_by_user_id for d in docs})
    return [
        AdminClientDocumentOut(
            id=d.id,
            client_id=d.client_id,
            client_name=client_names.get(d.client_id) if d.client_id else None,
            title=d.title,
            description=d.description,
            audience=d.audience,
            resource_type=d.resource_type,
            external_url=d.external_url,
            original_filename=d.original_filename,
            size_bytes=d.size_bytes,
            sha256=d.sha256,
            uploaded_at=d.created_at,
            updated_at=d.updated_at,
            uploaded_by_label=labels.get(d.uploaded_by_user_id),
            updated_by_label=labels.get(d.updated_by_user_id) if d.updated_by_user_id else None,
            file_replaced_at=d.file_replaced_at,
        )
        for d in docs
    ]


def _live_document(db: Session, document_id: uuid.UUID) -> ClientDocument | None:
    return (
        db.query(ClientDocument)
        .filter(ClientDocument.id == document_id, ClientDocument.deleted_at.is_(None))
        .first()
    )


def _eligible_client_for_upload(db: Session, client_id: uuid.UUID) -> Client:
    client = db.query(Client).filter(Client.id == client_id).first()
    if (
        client is None
        or not client.is_active
        or client.is_internal_bench
        or client.classification != "external"
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Client not found, inactive, or not an external client.",
        )
    return client


def _doc_to_client_out(d: ClientDocument) -> ClientDocumentOut:
    return ClientDocumentOut(
        id=d.id,
        title=d.title,
        description=d.description,
        audience=d.audience,
        resource_type=d.resource_type,
        external_url=d.external_url,
        uploaded_at=d.created_at,
        updated_at=d.updated_at,
        size_bytes=d.size_bytes,
    )


# --------------------------------------------------------------------------- #
# Client-facing (read-only)                                                   #
# --------------------------------------------------------------------------- #
@router.get("/filters", response_model=ClientDocumentFiltersOut)
def list_my_client_document_filters(
    scope: Scope = Depends(get_scope),
    permissions: PermissionSet = Depends(get_client_service_permissions),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ClientDocumentFiltersOut:
    """(v2.30.0) The clients this (effective, View-As-aware) user may filter
    Brochures & Documents by - the same eligibility rule the list and
    content endpoints enforce."""
    _require_enabled(settings)
    eligible = document_eligible_client_ids(db, scope, permissions, settings)
    rows = (
        db.query(Client.id, Client.name).filter(Client.id.in_(eligible)).order_by(Client.name).all()
        if eligible
        else []
    )
    return ClientDocumentFiltersOut(
        global_view=bool(eligible) and documents_global_view(permissions),
        clients=[DocumentClientOption(id=r.id, name=r.name) for r in rows],
    )


@router.get("", response_model=list[ClientDocumentGroupOut])
def list_my_client_documents(
    client_id: uuid.UUID | None = Query(default=None, description="Limit to one eligible client"),
    audience: str | None = Query(
        default=None, pattern="^(client_specific|all_clients)$", description="Limit to one audience"
    ),
    scope: Scope = Depends(get_scope),
    permissions: PermissionSet = Depends(get_client_service_permissions),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[ClientDocumentGroupOut]:
    _require_enabled(settings)
    eligible = document_eligible_client_ids(db, scope, permissions, settings)

    # Build filter: include all_clients docs + client_specific docs for eligible clients
    if client_id is not None:
        if client_id not in eligible:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
        # When filtering to one client: show that client's docs + all_clients docs
        docs_filter = or_(
            ClientDocument.client_id == client_id,
            ClientDocument.audience == AUDIENCE_ALL_CLIENTS,
        )
    elif eligible:
        docs_filter = or_(
            ClientDocument.client_id.in_(eligible),
            ClientDocument.audience == AUDIENCE_ALL_CLIENTS,
        )
    else:
        # No eligible clients — show only all_clients docs if the user has the permission
        from app.models.rbac import PERM_CLIENT_DOCUMENTS_VIEW
        if not permissions.has(PERM_CLIENT_DOCUMENTS_VIEW):
            return []
        docs_filter = ClientDocument.audience == AUDIENCE_ALL_CLIENTS

    if audience is not None:
        # (v2.30.0) Narrows - never widens - the eligibility filter above.
        docs_filter = and_(docs_filter, ClientDocument.audience == audience)

    docs = (
        db.query(ClientDocument)
        .filter(ClientDocument.deleted_at.is_(None), docs_filter)
        .order_by(ClientDocument.created_at.desc())
        .all()
    )

    # Collect client names for client_specific docs
    seen_client_ids = {d.client_id for d in docs if d.client_id is not None}
    if client_id is not None:
        display_clients = list(
            db.query(Client.id, Client.name).filter(Client.id == client_id).all()
        )
    else:
        display_clients = list(
            db.query(Client.id, Client.name).filter(Client.id.in_(seen_client_ids)).all()
        ) if seen_client_ids else []

    # Group documents
    by_client: dict[uuid.UUID, list[ClientDocumentOut]] = {c.id: [] for c in display_clients}
    all_clients_docs: list[ClientDocumentOut] = []

    for d in docs:
        doc_out = _doc_to_client_out(d)
        if d.audience == AUDIENCE_ALL_CLIENTS:
            all_clients_docs.append(doc_out)
        elif d.client_id is not None and d.client_id in by_client:
            by_client[d.client_id].append(doc_out)

    groups: list[ClientDocumentGroupOut] = []

    # All Clients group first (if any)
    if all_clients_docs:
        groups.append(
            ClientDocumentGroupOut(
                client_id=None,
                client_name=_ALL_CLIENTS_GROUP_NAME,
                documents=all_clients_docs,
            )
        )

    # Client-specific groups, sorted by name
    for c in sorted(display_clients, key=lambda c: c.name.lower()):
        docs_for_client = by_client.get(c.id, [])
        if docs_for_client:
            groups.append(
                ClientDocumentGroupOut(
                    client_id=c.id,
                    client_name=c.name,
                    documents=docs_for_client,
                )
            )

    return groups


@router.get("/{document_id}/content")
def read_my_client_document(
    document_id: uuid.UUID,
    disposition: str = Query(default="inline", pattern="^(inline|attachment)$"),
    scope: Scope = Depends(get_scope),
    permissions: PermissionSet = Depends(get_client_service_permissions),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _require_enabled(settings)
    doc = _live_document(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)

    if doc.resource_type == RESOURCE_TYPE_EXTERNAL_LINK:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This document is an external link and has no downloadable content.",
        )

    # Authorization: all_clients docs are accessible to any user with the permission;
    # client_specific docs are limited to users with an eligible relationship.
    if doc.audience == AUDIENCE_CLIENT_SPECIFIC:
        eligible = document_eligible_client_ids(db, scope, permissions, settings)
        if doc.client_id not in eligible:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    else:
        # all_clients: check base permission only (document_eligible_client_ids checks it too)
        from app.models.rbac import PERM_CLIENT_DOCUMENTS_VIEW
        if not permissions.has(PERM_CLIENT_DOCUMENTS_VIEW):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)

    return _pdf_response(doc, _read_document_bytes(doc, settings), disposition)


# --------------------------------------------------------------------------- #
# Management (client_documents.manage)                                        #
# --------------------------------------------------------------------------- #
_manage = require_permission(PERM_CLIENT_DOCUMENTS_MANAGE)


@admin_router.get("/clients", response_model=list[DocumentClientOption])
def admin_list_document_clients(
    admin: User = Depends(_manage),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[DocumentClientOption]:
    """Active external clients available for client_specific documents."""
    _require_enabled(settings)
    rows = (
        db.query(Client.id, Client.name)
        .filter(
            Client.is_active == true(),
            Client.is_internal_bench == false(),
            Client.classification == "external",
        )
        .order_by(Client.name)
        .all()
    )
    return [DocumentClientOption(id=r.id, name=r.name) for r in rows]


@admin_router.get("", response_model=AdminClientDocumentPage)
def admin_list_client_documents(
    client_id: uuid.UUID | None = Query(default=None),
    audience: str | None = Query(default=None, pattern="^(client_specific|all_clients)$"),
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=_ADMIN_PAGE_SIZE_MAX),
    admin: User = Depends(_manage),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminClientDocumentPage:
    _require_enabled(settings)
    query = db.query(ClientDocument).filter(ClientDocument.deleted_at.is_(None))
    if client_id is not None:
        query = query.filter(ClientDocument.client_id == client_id)
    if audience is not None:
        query = query.filter(ClientDocument.audience == audience)
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        query = query.filter(func.lower(ClientDocument.title).like(term))
    total = query.count()
    docs = (
        query.order_by(ClientDocument.created_at.desc(), ClientDocument.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return AdminClientDocumentPage(items=_admin_out(db, docs), total=total, page=page, page_size=page_size)


@admin_router.get("/{document_id}/content")
def admin_read_client_document(
    document_id: uuid.UUID,
    disposition: str = Query(default="inline", pattern="^(inline|attachment)$"),
    admin: User = Depends(_manage),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _require_enabled(settings)
    doc = _live_document(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    if doc.resource_type == RESOURCE_TYPE_EXTERNAL_LINK:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This document is an external link and has no downloadable content.",
        )
    return _pdf_response(doc, _read_document_bytes(doc, settings), disposition)


@admin_router.post("", response_model=AdminClientDocumentOut, status_code=status.HTTP_201_CREATED)
async def admin_upload_client_document(
    client_id: uuid.UUID | None = Form(default=None),
    title: str = Form(...),
    description: str | None = Form(default=None),
    audience: str = Form(default=AUDIENCE_CLIENT_SPECIFIC, pattern="^(client_specific|all_clients)$"),
    resource_type: str = Form(default=RESOURCE_TYPE_UPLOADED_FILE, pattern="^(uploaded_file|external_link)$"),
    external_url: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    admin: User = Depends(_manage),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminClientDocumentOut:
    _require_enabled(settings)
    clean_title = _clean_title(title)
    clean_description = _clean_description(description)

    # Audience-specific validation
    client: Client | None = None
    if audience == AUDIENCE_CLIENT_SPECIFIC:
        if client_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="A client must be selected for client-specific documents.",
            )
        client = _eligible_client_for_upload(db, client_id)
    # all_clients: client_id is ignored (stored as None)

    # Resource-type-specific validation
    if resource_type == RESOURCE_TYPE_EXTERNAL_LINK:
        clean_url = _validate_external_url(external_url or "")
        doc = ClientDocument(
            client_id=client.id if client else None,
            title=clean_title,
            description=clean_description,
            audience=audience,
            resource_type=RESOURCE_TYPE_EXTERNAL_LINK,
            external_url=clean_url,
            uploaded_by_user_id=admin.id,
        )
        try:
            db.add(doc)
            db.flush()
            record_audit_event(
                db, actor_user_id=admin.id, action="client_document.link_created",
                correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
                details={
                    "client_id": str(client.id) if client else None,
                    "audience": audience, "title": clean_title,
                },
                commit=False,
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        db.refresh(doc)
        return _admin_out(db, [doc])[0]

    # uploaded_file
    if file is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A PDF file is required for uploaded-file documents.",
        )
    body = await _read_validated_pdf(file, settings)
    object_name = _store_new_object(body, settings)
    doc = ClientDocument(
        client_id=client.id if client else None,
        title=clean_title,
        description=clean_description,
        audience=audience,
        resource_type=RESOURCE_TYPE_UPLOADED_FILE,
        original_filename=(file.filename or "document.pdf")[:255],
        storage_object_name=object_name,
        content_type=PDF_CONTENT_TYPE,
        size_bytes=len(body),
        sha256=hashlib.sha256(body).hexdigest(),
        uploaded_by_user_id=admin.id,
    )
    try:
        db.add(doc)
        db.flush()
        record_audit_event(
            db, actor_user_id=admin.id, action="client_document.uploaded",
            correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
            details={
                "client_id": str(client.id) if client else None,
                "audience": audience, "title": clean_title,
                "size_bytes": len(body), "sha256": doc.sha256,
            },
            commit=False,
        )
        db.commit()
    except Exception:
        db.rollback()
        _delete_object_best_effort(object_name, settings)
        raise
    db.refresh(doc)
    return _admin_out(db, [doc])[0]


@admin_router.patch("/{document_id}", response_model=AdminClientDocumentOut)
def admin_update_client_document(
    document_id: uuid.UUID,
    payload: ClientDocumentMetadataUpdate,
    admin: User = Depends(_manage),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminClientDocumentOut:
    _require_enabled(settings)
    doc = _live_document(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    changes: dict[str, dict] = {}
    fields = payload.model_fields_set

    if "title" in fields and payload.title is not None:
        new_title = _clean_title(payload.title)
        if new_title != doc.title:
            changes["title"] = {"from": doc.title, "to": new_title}
            doc.title = new_title

    if "description" in fields:
        new_desc = _clean_description(payload.description)
        if new_desc != doc.description:
            changes["description"] = {"from": doc.description, "to": new_desc}
            doc.description = new_desc

    if "audience" in fields and payload.audience is not None:
        if payload.audience != doc.audience:
            # Switching to all_clients: clear client_id
            if payload.audience == AUDIENCE_ALL_CLIENTS:
                changes["audience"] = {"from": doc.audience, "to": payload.audience}
                changes["client_id"] = {"from": str(doc.client_id) if doc.client_id else None, "to": None}
                doc.audience = AUDIENCE_ALL_CLIENTS
                doc.client_id = None
            # Switching to client_specific: require a client_id
            else:
                new_client_id = payload.client_id if "client_id" in fields else doc.client_id
                if new_client_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="A client_id is required when setting audience to client_specific.",
                    )
                _eligible_client_for_upload(db, new_client_id)
                changes["audience"] = {"from": doc.audience, "to": payload.audience}
                old_cid = str(doc.client_id) if doc.client_id else None
                changes["client_id"] = {"from": old_cid, "to": str(new_client_id)}
                doc.audience = AUDIENCE_CLIENT_SPECIFIC
                doc.client_id = new_client_id

    if "external_url" in fields and doc.resource_type == RESOURCE_TYPE_EXTERNAL_LINK:
        if payload.external_url is not None:
            new_url = _validate_external_url(payload.external_url)
            if new_url != doc.external_url:
                changes["external_url"] = {"from": doc.external_url, "to": new_url}
                doc.external_url = new_url
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="external_url cannot be cleared on an external_link document.",
            )

    if changes:
        doc.updated_by_user_id = admin.id
        record_audit_event(
            db, actor_user_id=admin.id, action="client_document.updated",
            correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
            details={"client_id": str(doc.client_id) if doc.client_id else None, "changes": changes},
            commit=False,
        )
        db.commit()
        db.refresh(doc)
    return _admin_out(db, [doc])[0]


@admin_router.put("/{document_id}/file", response_model=AdminClientDocumentOut)
async def admin_replace_client_document_file(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    admin: User = Depends(_manage),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminClientDocumentOut:
    _require_enabled(settings)
    doc = _live_document(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    if doc.resource_type == RESOURCE_TYPE_EXTERNAL_LINK:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot replace a file on an external_link document.",
        )
    body = await _read_validated_pdf(file, settings)

    new_object = _store_new_object(body, settings)
    old_object, old_sha = doc.storage_object_name, doc.sha256
    try:
        doc.storage_object_name = new_object
        doc.original_filename = (file.filename or doc.original_filename or "document.pdf")[:255]
        doc.size_bytes = len(body)
        doc.sha256 = hashlib.sha256(body).hexdigest()
        doc.file_replaced_at = datetime.now(UTC)
        doc.updated_by_user_id = admin.id
        db.flush()
        record_audit_event(
            db, actor_user_id=admin.id, action="client_document.replaced",
            correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
            details={
                "client_id": str(doc.client_id) if doc.client_id else None, "title": doc.title,
                "previous_sha256": old_sha, "sha256": doc.sha256, "size_bytes": len(body),
            },
            commit=False,
        )
        db.commit()
    except Exception:
        db.rollback()
        _delete_object_best_effort(new_object, settings)
        raise
    if old_object and not _delete_object_best_effort(old_object, settings):
        _record_cleanup_failure(db, admin.id, doc, old_object)
    db.refresh(doc)
    return _admin_out(db, [doc])[0]


@admin_router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_client_document(
    document_id: uuid.UUID,
    admin: User = Depends(_manage),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _require_enabled(settings)
    doc = _live_document(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    doc.deleted_at = datetime.now(UTC)
    doc.deleted_by_user_id = admin.id
    record_audit_event(
        db, actor_user_id=admin.id, action="client_document.deleted",
        correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
        details={
            "client_id": str(doc.client_id) if doc.client_id else None,
            "title": doc.title, "sha256": doc.sha256,
        },
        commit=False,
    )
    db.commit()
    if doc.resource_type == RESOURCE_TYPE_UPLOADED_FILE and doc.storage_object_name:
        if not _delete_object_best_effort(doc.storage_object_name, settings):
            _record_cleanup_failure(db, admin.id, doc, doc.storage_object_name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
