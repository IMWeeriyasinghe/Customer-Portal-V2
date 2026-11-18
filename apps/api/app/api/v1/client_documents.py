"""
Client Services - Brochures & Documents (v2.16.0).

Two routers:

* `router` (/client-documents) - client-facing, read-only. View-As-aware
  (get_scope / get_permissions), so an administrator previewing a client
  user sees exactly that user's documents. Every list and content read is
  limited to app/services/client_services.py::document_eligible_client_ids -
  a document of any other client is indistinguishable from a missing one
  (404), never a 403 that would confirm it exists.

* `admin_router` (/admin/client-documents) - Dijital Team management, gated on
  client_documents.manage for the REAL signed-in actor (require_permission),
  with every write refused during View-As.

Storage: app/services/content_storage.py::get_document_storage - a separate
private container/directory that the any-authenticated-user dashboard media
proxy cannot read. Files are only ever streamed through these endpoints;
no blob or SAS URL is ever handed to a browser.

Failure handling (no customer-visible metadata may point at a missing file):
- upload: blob written first, then the row committed; if the commit fails the
  new blob is deleted again. A blob write failure leaves no row (503).
- replace: new blob written under a NEW name, row updated and committed, and
  only then the old blob deleted. Any failure before the commit leaves the old
  file and row untouched (and removes the new blob). A failed post-commit
  cleanup only leaves an unreferenced blob, never a broken document; it is
  logged and recorded on the audit event for manual cleanup.
- delete: soft delete (row kept, deleted_at set) committed first, then the
  blob removed best-effort, with the same logging on failure.
"""
import hashlib
import logging
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import false, func, true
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
from app.models.client_document import ClientDocument
from app.models.rbac import PERM_CLIENT_DOCUMENTS_MANAGE
from app.models.user import User
from app.schemas.client_documents import (
    AdminClientDocumentOut,
    AdminClientDocumentPage,
    ClientDocumentGroupOut,
    ClientDocumentMetadataUpdate,
    ClientDocumentOut,
    DocumentClientOption,
)
from app.services.audit import record_audit_event
from app.services.client_services import document_eligible_client_ids
from app.services.content_storage import get_document_storage
from app.services.document_sniff import PDF_CONTENT_TYPE, sniff_pdf
from app.services.permissions import PermissionSet
from app.services.scope import Scope

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/client-documents", tags=["client-services"])
admin_router = APIRouter(prefix="/admin/client-documents", tags=["admin", "client-services"])

_NOT_FOUND = "Document not found"
_ADMIN_PAGE_SIZE_MAX = 100


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #
def _require_enabled(settings: Settings) -> None:
    if not settings.client_documents_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _content_disposition(disposition: str, filename: str) -> str:
    """RFC 6266/5987: an ASCII-safe fallback plus the exact UTF-8 name. The
    stored name is admin-supplied display text, so strip anything that could
    break out of the header (quotes, backslashes, control characters)."""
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
            "Content-Disposition": _content_disposition(disposition, doc.original_filename),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            # Rendered as a document (inline view), the response gets no
            # script/same-origin privileges even if opened directly.
            "Content-Security-Policy": "sandbox",
        },
    )


def _read_document_bytes(doc: ClientDocument, settings: Settings) -> bytes:
    body = get_document_storage(settings).read(doc.storage_object_name)
    if body is None:
        # Metadata without a file should never happen (see module docstring);
        # treat it as unavailable rather than serving anything else.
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
    """Audit rows are append-only, so a failed post-commit blob cleanup gets
    its own event (never an edit of the original one). The document itself
    is already consistent; this only flags an unreferenced object to remove."""
    record_audit_event(
        db, actor_user_id=actor_id, action="client_document.storage_cleanup_failed",
        correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
        details={"client_id": str(doc.client_id), "unreferenced_object": object_name},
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
    client_names = dict(
        db.query(Client.id, Client.name).filter(Client.id.in_({d.client_id for d in docs})).all()
    ) if docs else {}
    labels = _labels(db, {d.uploaded_by_user_id for d in docs} | {d.updated_by_user_id for d in docs})
    return [
        AdminClientDocumentOut(
            id=d.id,
            client_id=d.client_id,
            client_name=client_names.get(d.client_id, ""),
            title=d.title,
            description=d.description,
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
    # Documents are only ever visible for active external clients, so never
    # accept one that no client user could see.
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


# --------------------------------------------------------------------------- #
# Client-facing (read-only)                                                   #
# --------------------------------------------------------------------------- #
@router.get("", response_model=list[ClientDocumentGroupOut])
def list_my_client_documents(
    client_id: uuid.UUID | None = Query(default=None, description="Limit to one eligible client"),
    scope: Scope = Depends(get_scope),
    permissions: PermissionSet = Depends(get_client_service_permissions),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[ClientDocumentGroupOut]:
    _require_enabled(settings)
    eligible = document_eligible_client_ids(db, scope, permissions, settings)
    if client_id is not None:
        if client_id not in eligible:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
        eligible = {client_id}
    if not eligible:
        return []

    clients = db.query(Client.id, Client.name).filter(Client.id.in_(eligible)).all()
    docs = (
        db.query(ClientDocument)
        .filter(ClientDocument.client_id.in_(eligible), ClientDocument.deleted_at.is_(None))
        .order_by(ClientDocument.created_at.desc())
        .all()
    )
    by_client: dict[uuid.UUID, list[ClientDocumentOut]] = {c.id: [] for c in clients}
    for d in docs:
        by_client[d.client_id].append(
            ClientDocumentOut(
                id=d.id,
                title=d.title,
                description=d.description,
                uploaded_at=d.created_at,
                updated_at=d.updated_at,
                size_bytes=d.size_bytes,
            )
        )
    return [
        ClientDocumentGroupOut(client_id=c.id, client_name=c.name, documents=by_client[c.id])
        for c in sorted(clients, key=lambda c: c.name.lower())
    ]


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
    if doc is None or doc.client_id not in document_eligible_client_ids(db, scope, permissions, settings):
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
    """The clients a document may be uploaded for (active, external) - its own
    narrow picker so client_documents.manage never needs /admin/clients/lookup
    (gated on access/team permissions this capability must not imply)."""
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
    return _pdf_response(doc, _read_document_bytes(doc, settings), disposition)


@admin_router.post("", response_model=AdminClientDocumentOut, status_code=status.HTTP_201_CREATED)
async def admin_upload_client_document(
    client_id: uuid.UUID = Form(...),
    title: str = Form(...),
    description: str | None = Form(default=None),
    file: UploadFile = File(...),
    admin: User = Depends(_manage),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminClientDocumentOut:
    _require_enabled(settings)
    clean_title = _clean_title(title)
    clean_description = _clean_description(description)
    client = _eligible_client_for_upload(db, client_id)
    body = await _read_validated_pdf(file, settings)

    object_name = _store_new_object(body, settings)
    doc = ClientDocument(
        client_id=client.id,
        title=clean_title,
        description=clean_description,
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
                "client_id": str(client.id), "client_name": client.name, "title": clean_title,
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
    changes: dict[str, dict[str, str | None]] = {}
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
    if changes:
        doc.updated_by_user_id = admin.id
        record_audit_event(
            db, actor_user_id=admin.id, action="client_document.updated",
            correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
            details={"client_id": str(doc.client_id), "changes": changes},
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
    body = await _read_validated_pdf(file, settings)

    new_object = _store_new_object(body, settings)
    old_object, old_sha = doc.storage_object_name, doc.sha256
    try:
        doc.storage_object_name = new_object
        doc.original_filename = (file.filename or doc.original_filename)[:255]
        doc.size_bytes = len(body)
        doc.sha256 = hashlib.sha256(body).hexdigest()
        doc.file_replaced_at = datetime.now(UTC)
        doc.updated_by_user_id = admin.id
        db.flush()
        record_audit_event(
            db, actor_user_id=admin.id, action="client_document.replaced",
            correlation_id=str(doc.id), target_type="client_document", target_id=str(doc.id),
            details={
                "client_id": str(doc.client_id), "title": doc.title,
                "previous_sha256": old_sha, "sha256": doc.sha256, "size_bytes": len(body),
            },
            commit=False,
        )
        db.commit()
    except Exception:
        db.rollback()
        _delete_object_best_effort(new_object, settings)
        raise
    # Only after the row points at the new file: remove the old one.
    if not _delete_object_best_effort(old_object, settings):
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
        details={"client_id": str(doc.client_id), "title": doc.title, "sha256": doc.sha256},
        commit=False,
    )
    db.commit()
    if not _delete_object_best_effort(doc.storage_object_name, settings):
        _record_cleanup_failure(db, admin.id, doc, doc.storage_object_name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
