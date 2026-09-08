"""
Shared server-side pagination helpers for the Management list endpoints.

Two shapes, both keeping the existing ``response_model=list[X]`` (so the
current frontend keeps working unchanged) and putting page metadata in
response headers:

* **Offset** - for the small, bounded admin lists (users, clients, employees,
  relationships, pre-assignments, derived-access grants). ``page`` /
  ``page_size`` with a deterministic secondary sort on ``id``. When ``page`` is
  not supplied the caller's endpoint keeps its historical behaviour.
  Emits ``X-Total-Count``, ``X-Page``, ``X-Page-Size``, ``X-Total-Pages``.

* **Keyset (cursor)** - for the append-only, strictly time-ordered logs
  (audit events, sync runs). The cursor is an opaque base64 of
  ``"<iso-timestamp>|<id>"``; the predicate is the SQL-Server-compatible
  expanded form ``ts < :ts OR (ts = :ts AND id < :id)`` (never row-value
  tuple syntax). Emits ``X-Next-Cursor`` (absent when the page is the last).

Defaults and caps live here so every endpoint agrees.
"""
from __future__ import annotations

import base64
import binascii
import uuid
from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException, Response, status

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100
DEFAULT_KEYSET_LIMIT = 50
MAX_KEYSET_LIMIT = 200


@dataclass(frozen=True)
class OffsetPage:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def resolve_offset_page(page: int | None, page_size: int | None) -> OffsetPage | None:
    """
    Returns an OffsetPage when the caller asked to paginate (``page`` given),
    else None so the endpoint keeps its pre-pagination behaviour. ``page_size``
    is clamped to [1, MAX_PAGE_SIZE]; a bad ``page`` (< 1) is a 422-equivalent
    400 rather than a silent reset.
    """
    if page is None:
        return None
    if page < 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="page must be >= 1")
    size = page_size or DEFAULT_PAGE_SIZE
    size = max(1, min(size, MAX_PAGE_SIZE))
    return OffsetPage(page=page, page_size=size)


def set_offset_headers(response: Response, *, total: int, page: OffsetPage) -> None:
    total_pages = max(1, (total + page.page_size - 1) // page.page_size)
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Page"] = str(page.page)
    response.headers["X-Page-Size"] = str(page.page_size)
    response.headers["X-Total-Pages"] = str(total_pages)


def clamp_keyset_limit(limit: int | None) -> int:
    return max(1, min(limit or DEFAULT_KEYSET_LIMIT, MAX_KEYSET_LIMIT))


@dataclass(frozen=True)
class KeysetCursor:
    ts: datetime
    row_id: uuid.UUID


def decode_cursor(raw: str | None) -> KeysetCursor | None:
    if not raw:
        return None
    try:
        decoded = base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8")
        ts_str, id_str = decoded.split("|", 1)
        return KeysetCursor(ts=datetime.fromisoformat(ts_str), row_id=uuid.UUID(id_str))
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed pagination cursor"
        ) from exc


def encode_cursor(ts: datetime, row_id: uuid.UUID) -> str:
    raw = f"{ts.isoformat()}|{row_id}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def keyset_predicate(ts_col, id_col, cursor: KeysetCursor):
    """
    ``ts_col < cursor.ts OR (ts_col = cursor.ts AND id_col < cursor.row_id)``
    - the descending keyset predicate in its expanded, SQL-Server-safe form.
    """
    from sqlalchemy import and_, or_

    return or_(ts_col < cursor.ts, and_(ts_col == cursor.ts, id_col < cursor.row_id))


def set_next_cursor_header(response: Response, next_cursor: str | None) -> None:
    if next_cursor:
        response.headers["X-Next-Cursor"] = next_cursor
