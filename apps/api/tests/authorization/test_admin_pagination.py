"""
Server-side pagination for the Management list endpoints.

* Offset (users / clients / employees / relationships / pre-assignments /
  derived-access grants): ``page`` + ``page_size`` -> X-Total-Count / X-Page /
  X-Page-Size / X-Total-Pages headers; deterministic order; when ``page`` is
  absent the endpoint keeps its historical (unpaginated) behaviour.
* Keyset (audit-events / sync-runs): opaque ``cursor`` -> next page after the
  last row on (timestamp DESC, id DESC), X-Next-Cursor header, absent on the
  final page.
"""
from datetime import UTC, datetime, timedelta

import pytest

from app.models.audit import AuditEvent
from app.models.sync import SyncRun
from app.models.user import User


@pytest.fixture()
def many_users(seeded):
    db = seeded["db"]
    for i in range(30):
        db.add(
            User(
                entra_object_id=f"pg-oid-{i}",
                email=f"pageuser{i:02d}@example.com",
                email_normalized=f"pageuser{i:02d}@example.com",
                display_name=f"Page User {i:02d}",
            )
        )
    db.commit()
    return seeded


def test_users_offset_pagination_headers_and_slicing(many_users, client_factory):
    c = client_factory("admin")
    r1 = c.get("/api/v1/admin/users?page=1&page_size=10")
    assert r1.status_code == 200
    assert r1.headers["X-Page"] == "1"
    assert r1.headers["X-Page-Size"] == "10"
    total = int(r1.headers["X-Total-Count"])
    assert total >= 39  # 9 seeded + 30 added
    assert int(r1.headers["X-Total-Pages"]) == (total + 9) // 10
    page1 = [u["id"] for u in r1.json()]
    assert len(page1) == 10

    r2 = c.get("/api/v1/admin/users?page=2&page_size=10")
    page2 = [u["id"] for u in r2.json()]
    assert set(page1).isdisjoint(page2)
    # deterministic order across pages (email, id)
    emails = [u["email"] for u in (r1.json() + r2.json())]
    assert emails == sorted(emails)


def test_users_without_page_param_is_unchanged(many_users, client_factory):
    r = client_factory("admin").get("/api/v1/admin/users")
    assert r.status_code == 200
    assert "X-Page" not in r.headers
    # historical behaviour: full list up to the safety limit, ordered by email
    emails = [u["email"] for u in r.json()]
    assert emails == sorted(emails)


def test_users_page_size_is_capped(many_users, client_factory):
    r = client_factory("admin").get("/api/v1/admin/users?page=1&page_size=9999")
    assert r.status_code == 422  # exceeds le=MAX_PAGE_SIZE on the Query


def test_users_search_still_applies_with_pagination(many_users, client_factory):
    r = client_factory("admin").get("/api/v1/admin/users?q=pageuser0&page=1&page_size=5")
    assert r.status_code == 200
    assert all("pageuser0" in u["email"] for u in r.json())
    assert int(r.headers["X-Total-Count"]) == 10  # pageuser00..09


def test_clients_and_relationships_paginate(seeded, client_factory):
    c = client_factory("admin")
    rc = c.get("/api/v1/admin/clients?page=1&page_size=2")
    assert rc.status_code == 200 and rc.headers["X-Total-Count"] == "3"
    assert len(rc.json()) == 2
    rr = c.get("/api/v1/admin/relationships?page=1&page_size=2")
    assert rr.status_code == 200 and "X-Total-Count" in rr.headers


def test_employees_paginate_and_filter(seeded, client_factory):
    c = client_factory("admin")
    r = c.get("/api/v1/admin/employees?page=1&page_size=2")
    assert r.status_code == 200
    assert int(r.headers["X-Total-Count"]) == 5
    assert len(r.json()) == 2
    r2 = c.get("/api/v1/admin/employees?q=nadia")
    assert r2.status_code == 200
    assert all("nadia" in e["display_name"].lower() for e in r2.json())


@pytest.fixture()
def many_audit_events(seeded):
    db = seeded["db"]
    admin = seeded["users"]["admin"]
    base = datetime(2026, 1, 1, tzinfo=UTC)
    for i in range(25):
        db.add(
            AuditEvent(
                actor_user_id=admin.id,
                action="role.granted",
                correlation_id=str(admin.id),
                target_type="user",
                target_id=str(admin.id),
                details={"n": i},
                created_at=base + timedelta(minutes=i),
            )
        )
    db.commit()
    return seeded


def test_audit_events_keyset_pagination(many_audit_events, client_factory):
    c = client_factory("admin")
    r1 = c.get("/api/v1/admin/audit-events?cursor=&limit=10")
    assert r1.status_code == 200
    page1 = r1.json()
    assert len(page1) == 10
    # newest first
    ts = [e["created_at"] for e in page1]
    assert ts == sorted(ts, reverse=True)
    cursor = r1.headers["X-Next-Cursor"]
    assert cursor

    r2 = c.get(f"/api/v1/admin/audit-events?cursor={cursor}&limit=10")
    page2 = r2.json()
    assert {e["id"] for e in page1}.isdisjoint({e["id"] for e in page2})
    assert page1[-1]["created_at"] >= page2[0]["created_at"]

    # walk to the end - X-Next-Cursor disappears on the last page
    r3 = c.get(f"/api/v1/admin/audit-events?cursor={r2.headers['X-Next-Cursor']}&limit=10")
    assert "X-Next-Cursor" not in r3.headers


def test_audit_events_malformed_cursor_is_400(many_audit_events, client_factory):
    r = client_factory("admin").get("/api/v1/admin/audit-events?cursor=not-a-real-cursor")
    assert r.status_code == 400


@pytest.fixture()
def many_sync_runs(seeded):
    db = seeded["db"]
    base = datetime(2026, 2, 1, tzinfo=UTC)
    for i in range(15):
        db.add(
            SyncRun(
                correlation_id=f"sr-{i}",
                status="SUCCESS" if i % 2 else "FAILED",
                mode="LIVE",
                source="scheduled",
                started_at=base + timedelta(hours=i),
                completed_at=base + timedelta(hours=i, minutes=5),
                step_results={},
            )
        )
    db.commit()
    return seeded


def test_sync_runs_keyset_and_status_filter(many_sync_runs, client_factory):
    c = client_factory("admin")
    r1 = c.get("/api/v1/admin/sync-runs?cursor=&limit=5")
    assert r1.status_code == 200
    assert len(r1.json()) == 5
    assert r1.headers.get("X-Next-Cursor")
    started = [x["started_at"] for x in r1.json()]
    assert started == sorted(started, reverse=True)

    r2 = c.get("/api/v1/admin/sync-runs?status=FAILED")
    assert r2.status_code == 200
    assert all(x["status"] == "FAILED" for x in r2.json())


def test_sync_runs_without_cursor_is_unchanged(seeded, client_factory):
    r = client_factory("admin").get("/api/v1/admin/sync-runs")
    assert r.status_code == 200
    assert "X-Next-Cursor" not in r.headers  # nothing beyond the (small) default page
