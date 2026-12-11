"""
Branded Merchandise catalogue (v2.20.0): Management CRUD + lifecycle, variant
and measurement validation, private image storage and delivery, customer
visibility, request-time availability, immutable snapshots, HubSpot payload,
optional customer artwork, View-As and client isolation. HubSpot is faked;
storage is the local backend in a per-test temp directory.
"""

import struct
import uuid
import zlib
from datetime import UTC, datetime, timedelta

import pytest

from app.api.v1.merchandise import get_transport
from app.core.config import Settings, get_settings
from app.main import app
from app.models.audit import AuditEvent
from app.models.merchandise_catalogue import (
    MerchandiseProduct,
    MerchandiseProductImage,
    MerchandiseRequestArtwork,
    MerchandiseVariant,
)
from app.models.merchandise_request import MerchandiseRequest
from app.models.rbac import (
    ALL_PERMISSIONS,
    BASELINE_PERMISSIONS,
    PERM_MERCHANDISE_CATALOGUE_MANAGE,
    PERM_MERCHANDISE_CATALOGUE_VIEW,
    UserPermissionGrant,
)

ADMIN = "/api/v1/admin/merchandise-catalogue"


class As:
    """client_factory switches a process-global identity override, so a client
    created earlier would silently act as whoever was created last. This
    re-applies the intended identity on every call."""

    def __init__(self, factory, key):
        self._factory, self._key = factory, key

    def __getattr__(self, name):
        return getattr(self._factory(self._key), name)


class FakeTransport:
    name = "null"

    def __init__(self):
        self.created: list = []
        self.result: object = None

    def create_ticket(self, draft):
        self.created.append(draft)
        return self.result

    def find_ticket_by_reference(self, reference):
        return None


@pytest.fixture()
def fake():
    transport = FakeTransport()
    app.dependency_overrides[get_transport] = lambda: transport
    yield transport
    app.dependency_overrides.pop(get_transport, None)


@pytest.fixture()
def settings(tmp_path):
    s = Settings(
        environment="test",
        hubspot_transport="null",
        merchandise_images_dir=str(tmp_path / "images"),
        merchandise_artwork_dir=str(tmp_path / "artwork"),
        merchandise_image_max_bytes=200_000,
        merchandise_image_max_dimension=4000,
        merchandise_artwork_max_bytes=100_000,
    )
    app.dependency_overrides[get_settings] = lambda: s
    yield s
    app.dependency_overrides.pop(get_settings, None)


def png(w: int = 8, h: int = 6) -> bytes:
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    raw = b"".join(b"\0" + b"\x10\x20\x30" * w for _ in range(h))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def jpeg(w: int = 16, h: int = 9) -> bytes:
    return (
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        + b"\xff\xc0\x00\x11\x08"
        + h.to_bytes(2, "big")
        + w.to_bytes(2, "big")
        + b"\x03"
        + b"\x00" * 9
        + b"\xff\xd9"
    )


def webp(w: int = 30, h: int = 20) -> bytes:
    body = (
        b"WEBPVP8X" + b"\x0a\0\0\0" + b"\0\0\0\0" + (w - 1).to_bytes(3, "little") + (h - 1).to_bytes(3, "little")
    )
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def grant(seeded, user_key: str, key: str) -> None:
    db = seeded["db"]
    db.add(UserPermissionGrant(user_id=seeded["users"][user_key].id, permission_key=key, reason="test"))
    db.commit()


def create(c, **fields) -> dict:
    body = {"name": "Dijital Team Polo", "product_type": "T-Shirt", **fields}
    resp = c.post(f"{ADMIN}/products", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def tshirt(c) -> dict:
    """Scenario A configuration: sizes S-XL, Navy/Black, cm measurements,
    five explicit variants (one unavailable)."""
    p = create(
        c,
        description="Breathable cotton polo with embroidered logo.",
        sku="POLO-01",
        sizes=["S", "M", "L", "XL"],
        colours=[{"name": "Navy", "hex": "#1f2a44"}, {"name": "Black"}],
        measurement_fields=["Chest width (garment, flat)", "Shoulder width", "Garment length"],
        measurements={
            "S": {"Chest width (garment, flat)": 48, "Shoulder width": 42, "Garment length": 68},
            "M": {"Chest width (garment, flat)": 51, "Shoulder width": 44, "Garment length": 70},
            "L": {"Chest width (garment, flat)": 54, "Shoulder width": 46, "Garment length": 72},
        },
        size_note="Measured flat, armpit to armpit.",
    )
    resp = c.put(
        f"{ADMIN}/products/{p['id']}/variants",
        json={
            "variants": [
                {"size": "S", "colour": "Navy"},
                {"size": "M", "colour": "Navy", "sku": "POLO-01-M-NVY"},
                {"size": "L", "colour": "Navy"},
                {"size": "M", "colour": "Black"},
                {"size": "XL", "colour": "Black", "is_available": False},
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def upload(c, product_id, body=None, filename="photo.png", kind="photo", ctype="image/png"):
    return c.post(
        f"{ADMIN}/products/{product_id}/images",
        files={"file": (filename, body if body is not None else png(), ctype)},
        data={"kind": kind, "alt_text": "Front view"},
    )


def publish(c, product_id, action="publish"):
    return c.post(f"{ADMIN}/products/{product_id}/status", json={"action": action})


def variant(product: dict, size: str, colour: str) -> dict:
    return next(v for v in product["variants"] if v["size"] == size and v["colour"] == colour)


def request_body(client_id, product, var, key=None, **extra):
    return {
        "client_id": str(client_id),
        "item_key": "branded_merchandise",
        "product_id": product["id"],
        "variant_id": var["id"],
        "quantity": 3,
        "comment": "Deliver to reception",
        "idempotency_key": str(key or uuid.uuid4()),
        **extra,
    }


def submit(c, body, headers=None):
    return c.post("/api/v1/merchandise/requests", json=body, headers=headers or {})


# --------------------------------------------------------------------------- #
# Permissions                                                                 #
# --------------------------------------------------------------------------- #
def test_catalogue_permissions_are_management_keys_held_by_portal_admin():
    assert PERM_MERCHANDISE_CATALOGUE_VIEW in ALL_PERMISSIONS
    assert PERM_MERCHANDISE_CATALOGUE_MANAGE in ALL_PERMISSIONS
    assert PERM_MERCHANDISE_CATALOGUE_VIEW not in BASELINE_PERMISSIONS
    assert PERM_MERCHANDISE_CATALOGUE_MANAGE not in BASELINE_PERMISSIONS


@pytest.mark.parametrize("user_key", ["client_user_a", "manager_wide_a", "diji_cs_ab", "no_relationship"])
def test_catalogue_management_is_refused_without_permission(client_factory, seeded, settings, user_key):
    c = client_factory(user_key)
    assert c.get(f"{ADMIN}/products").status_code == 403
    assert c.post(f"{ADMIN}/products", json={"name": "Cap", "product_type": "Cap"}).status_code == 403
    assert c.get(f"{ADMIN}/preview").status_code == 403


def test_view_permission_reads_but_cannot_write(client_factory, seeded, settings):
    product = create(As(client_factory, "admin"))
    grant(seeded, "no_relationship", PERM_MERCHANDISE_CATALOGUE_VIEW)
    viewer = As(client_factory, "no_relationship")
    assert viewer.get(f"{ADMIN}/products").json()["total"] == 1
    assert viewer.get(f"{ADMIN}/products/{product['id']}").status_code == 200
    assert viewer.get(f"{ADMIN}/preview").status_code == 200
    assert viewer.patch(f"{ADMIN}/products/{product['id']}", json={"name": "X polo"}).status_code == 403
    assert publish(viewer, product["id"]).status_code == 403
    assert upload(viewer, product["id"]).status_code == 403
    # Catalogue rights never confer customer eligibility.
    assert viewer.get("/api/v1/merchandise/catalogue").status_code == 404


def test_manage_grant_allows_writes_without_any_customer_relationship(client_factory, seeded, settings):
    grant(seeded, "no_relationship", PERM_MERCHANDISE_CATALOGUE_MANAGE)
    c = As(client_factory, "no_relationship")
    product = create(c, name="Branded cap", product_type="Cap")
    assert product["status"] == "DRAFT"
    assert c.get(f"{ADMIN}/products").status_code == 200  # .manage implies reading
    assert c.get("/api/v1/merchandise/catalogue").status_code == 404


def test_unauthenticated_is_rejected(client_factory, seeded, settings):
    c = As(client_factory, None)
    assert c.get(f"{ADMIN}/products").status_code == 401
    assert c.get(f"/api/v1/merchandise/catalogue/images/{uuid.uuid4()}").status_code == 401


# --------------------------------------------------------------------------- #
# Product CRUD + validation                                                   #
# --------------------------------------------------------------------------- #
def test_create_starts_as_draft_hidden_from_customers_and_is_audited(client_factory, seeded, settings):
    product = create(As(client_factory, "admin"))
    assert product["status"] == "DRAFT" and product["sku"] is None  # SKU optional
    assert As(client_factory, "client_user_a").get("/api/v1/merchandise/catalogue").json()["products"] == []
    preview = As(client_factory, "admin").get(f"{ADMIN}/preview").json()
    assert [p["name"] for p in preview] == ["Dijital Team Polo"]
    actions = {e.action for e in seeded["db"].query(AuditEvent).all()}
    assert "merchandise_product.created" in actions


def test_edit_persists_and_failed_edit_changes_nothing(client_factory, seeded, settings):
    c = As(client_factory, "admin")
    product = tshirt(c)
    resp = c.patch(f"{ADMIN}/products/{product['id']}", json={"name": "Polo Shirt", "description": "Updated"})
    assert resp.status_code == 200 and resp.json()["name"] == "Polo Shirt"
    bad = c.patch(
        f"{ADMIN}/products/{product['id']}",
        json={"name": "Should not stick", "measurements": {"XXL": {"Shoulder width": 50}}},
    )
    assert bad.status_code == 422
    seeded["db"].expire_all()
    row = seeded["db"].get(MerchandiseProduct, uuid.UUID(product["id"]))
    assert row.name == "Polo Shirt" and "XXL" not in row.measurements


@pytest.mark.parametrize(
    "fields",
    [
        {"sizes": ["M", "m"]},  # duplicate (case-insensitive)
        {"colours": [{"name": "Navy"}, {"name": "navy"}]},
        {"colours": [{"name": "Navy", "hex": "blue"}]},
        {"sizes": ["S"], "measurement_fields": ["Chest"], "measurements": {"S": {"Chest": 0}}},
        {"sizes": ["S"], "measurement_fields": ["Chest"], "measurements": {"S": {"Chest": 5000}}},
        {"sizes": ["S"], "measurement_fields": ["Chest"], "measurements": {"S": {"Waist": 40}}},
        {"sizes": ["S"], "measurement_fields": ["Chest"], "measurements": {"M": {"Chest": 40}}},
        {"measurement_fields": ["Length"], "measurements": {"S": {"Length": 40}}},  # unsized product
        {"unknown": "x"},
    ],
)
def test_invalid_product_configuration_is_rejected(client_factory, seeded, settings, fields):
    product = create(As(client_factory, "admin"))
    assert As(client_factory, "admin").patch(f"{ADMIN}/products/{product['id']}", json=fields).status_code == 422


@pytest.mark.parametrize(
    "variants",
    [
        [{"size": "M", "colour": "Navy"}, {"size": "M", "colour": "Navy"}],  # duplicate
        [{"size": "XXL", "colour": "Navy"}],  # size not offered
        [{"size": "M", "colour": "Red"}],  # colour not offered
        [{"size": "", "colour": "Navy"}],  # sized product needs a size
        [{"size": "M", "colour": ""}],  # coloured product needs a colour
        [{"size": "M", "colour": "Navy", "measurements": {"Waist": 30}}],  # unknown measurement
    ],
)
def test_invalid_variants_are_rejected(client_factory, seeded, settings, variants):
    c = As(client_factory, "admin")
    product = tshirt(c)
    resp = c.put(f"{ADMIN}/products/{product['id']}/variants", json={"variants": variants})
    assert resp.status_code == 422, resp.text
    assert len(c.get(f"{ADMIN}/products/{product['id']}").json()["variants"]) == 5


def test_option_used_by_a_variant_cannot_be_removed(client_factory, seeded, settings):
    c = As(client_factory, "admin")
    product = tshirt(c)
    resp = c.patch(f"{ADMIN}/products/{product['id']}", json={"colours": [{"name": "Navy"}]})
    assert resp.status_code == 409


def test_measurements_are_only_what_management_entered(client_factory, seeded, settings):
    product = tshirt(As(client_factory, "admin"))
    assert "XL" not in product["measurements"]  # nothing invented for XL
    assert product["measurements"]["M"]["Shoulder width"] == 44


# --------------------------------------------------------------------------- #
# Publication lifecycle                                                       #
# --------------------------------------------------------------------------- #
def test_publish_requires_a_requestable_configuration(client_factory, seeded, settings):
    c = As(client_factory, "admin")
    product = create(c)
    resp = publish(c, product["id"])
    assert resp.status_code == 409 and "variant" in resp.json()["detail"]
    c.patch(f"{ADMIN}/products/{product['id']}", json={"sizes": ["M"]})
    c.put(f"{ADMIN}/products/{product['id']}/variants", json={"variants": [{"size": "M", "is_available": False}]})
    assert publish(c, product["id"]).status_code == 409
    # Explicitly unavailable products may be published (shown, not requestable).
    c.patch(f"{ADMIN}/products/{product['id']}", json={"is_available": False})
    assert publish(c, product["id"]).json()["status"] == "PUBLISHED"


def test_published_product_must_stay_requestable(client_factory, seeded, settings):
    c = As(client_factory, "admin")
    product = tshirt(c)
    assert publish(c, product["id"]).status_code == 200
    all_unavailable = [{**v, "is_available": False} for v in product["variants"]]
    for v in all_unavailable:
        v.pop("in_use")
    resp = c.put(f"{ADMIN}/products/{product['id']}/variants", json={"variants": all_unavailable})
    assert resp.status_code == 409


def test_lifecycle_transitions(client_factory, seeded, settings):
    c = As(client_factory, "admin")
    product = tshirt(c)
    pid = product["id"]
    assert publish(c, pid, "unpublish").status_code == 409  # draft cannot be unpublished
    assert publish(c, pid).json()["status"] == "PUBLISHED"
    assert publish(c, pid, "unpublish").json()["status"] == "UNPUBLISHED"
    assert publish(c, pid).json()["status"] == "PUBLISHED"
    archived = publish(c, pid, "archive").json()
    assert archived["status"] == "ARCHIVED" and archived["archived_at"]
    assert c.patch(f"{ADMIN}/products/{pid}", json={"name": "Nope"}).status_code == 409
    assert c.get(f"{ADMIN}/products").json()["total"] == 0  # archived hidden by default
    assert c.get(f"{ADMIN}/products?include_archived=true").json()["total"] == 1
    assert publish(c, pid, "restore").json()["status"] == "UNPUBLISHED"


def test_list_search_filter_and_pagination(client_factory, seeded, settings):
    c = As(client_factory, "admin")
    for i in range(3):
        create(c, name=f"Polo {i}", product_type="T-Shirt", display_order=i)
    create(c, name="Golf umbrella", product_type="Umbrella", sku="UMB-9")
    assert c.get(f"{ADMIN}/products?q=umbr").json()["total"] == 1
    assert c.get(f"{ADMIN}/products?q=UMB-9").json()["total"] == 1
    page = c.get(f"{ADMIN}/products?page=2&page_size=2").json()
    assert page["total"] == 4 and len(page["items"]) == 2
    assert c.get(f"{ADMIN}/products?status=PUBLISHED").json()["total"] == 0
    assert c.get(f"{ADMIN}/products?status=BOGUS").status_code == 422


# --------------------------------------------------------------------------- #
# Images                                                                      #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("body", "name", "ctype", "status"),
    [
        (b"not an image at all", "photo.png", "image/png", 400),
        (b"GIF89a" + b"\0" * 20, "photo.gif", "image/gif", 400),  # GIF not accepted
        (png(), "photo.txt", "text/plain", 400),  # extension mismatch
        (png(), "photo.png", "application/x-msdownload", 400),  # declared type mismatch
        (png()[:20], "photo.png", "image/png", 400),  # truncated header
        (png(5000, 10), "big.png", "image/png", 400),  # dimension limit
        (b"\x89PNG\r\n\x1a\n" + b"\0" * 300_000, "huge.png", "image/png", 413),  # size limit
        (b"", "empty.png", "image/png", 400),
    ],
)
def test_invalid_images_are_rejected_and_nothing_is_stored(
    client_factory, seeded, settings, body, name, ctype, status
):
    c = As(client_factory, "admin")
    product = create(c)
    assert upload(c, product["id"], body, name, ctype=ctype).status_code == status
    assert seeded["db"].query(MerchandiseProductImage).count() == 0


def test_jpeg_png_webp_upload_reorder_replace_and_remove(client_factory, seeded, settings, tmp_path):
    c = As(client_factory, "admin")
    product = tshirt(c)
    pid = product["id"]
    for body, name, ctype in (
        (png(), "a.png", "image/png"),
        (jpeg(), "b.jpg", "image/jpeg"),
        (webp(), "c.webp", "image/webp"),
    ):
        assert upload(c, pid, body, name, ctype=ctype).status_code == 201
    photos = c.get(f"{ADMIN}/products/{pid}").json()["images"]
    assert [(p["width"], p["height"]) for p in photos] == [(8, 6), (16, 9), (30, 20)]
    assert all(p["url"].startswith("/api/v1/merchandise/catalogue/images/") and "?v=" in p["url"] for p in photos)
    # Change the primary image by reordering.
    order = [photos[2]["id"], photos[0]["id"], photos[1]["id"]]
    reordered = c.put(f"{ADMIN}/products/{pid}/images-order", json={"image_ids": order}).json()
    assert [p["id"] for p in reordered["images"]] == order
    assert c.get(f"{ADMIN}/products").json()["items"][0]["primary_image"]["id"] == order[0]
    assert c.put(f"{ADMIN}/products/{pid}/images-order", json={"image_ids": order[:2]}).status_code == 409
    # Replace: same image id, new content version, old object removed.
    stored = {p.name for p in (tmp_path / "images").iterdir()}
    before = next(p for p in reordered["images"] if p["id"] == order[1])
    after = c.put(
        f"{ADMIN}/products/{pid}/images/{order[1]}/file", files={"file": ("n.png", png(12, 12), "image/png")}
    ).json()
    replaced = next(p for p in after["images"] if p["id"] == order[1])
    assert replaced["url"] != before["url"] and replaced["width"] == 12
    now_stored = {p.name for p in (tmp_path / "images").iterdir()}
    assert len(now_stored) == len(stored) and now_stored != stored
    # Remove: row and object gone.
    removed = c.delete(f"{ADMIN}/products/{pid}/images/{order[0]}").json()
    assert order[0] not in [p["id"] for p in removed["images"]]
    assert len(list((tmp_path / "images").iterdir())) == 2


def test_size_guide_is_single_and_replaced(client_factory, seeded, settings, tmp_path):
    c = As(client_factory, "admin")
    product = tshirt(c)
    first = upload(c, product["id"], png(20, 20), "guide.png", kind="size_guide").json()["size_guide"]
    second = upload(c, product["id"], png(30, 30), "guide2.png", kind="size_guide").json()
    assert second["size_guide"]["id"] != first["id"] and second["images"] == []
    assert seeded["db"].query(MerchandiseProductImage).count() == 1
    assert len(list((tmp_path / "images").iterdir())) == 1


def test_storage_write_failure_leaves_no_metadata(client_factory, seeded, settings, monkeypatch):
    from app.api.v1 import merchandise_catalogue as module

    class Broken:
        def write(self, name, body):
            raise OSError("storage unavailable")

    monkeypatch.setattr(module, "get_merchandise_image_storage", lambda s: Broken())
    product = create(As(client_factory, "admin"))
    resp = upload(As(client_factory, "admin"), product["id"])
    assert resp.status_code == 503 and "storage" not in resp.json()["detail"].lower().replace("stored", "")
    assert seeded["db"].query(MerchandiseProductImage).count() == 0


def test_image_delivery_authorization(client_factory, seeded, settings):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    image = upload(admin, product["id"]).json()["images"][0]
    url = image["url"]
    customer = As(client_factory, "client_user_a")
    # Draft: Management preview only.
    assert admin.get(url).status_code == 200
    assert customer.get(url).status_code == 404
    publish(admin, product["id"])
    resp = customer.get(url)
    assert resp.status_code == 200 and resp.content == png()
    assert resp.headers["content-type"] == "image/png"
    assert resp.headers["cache-control"] == "private, max-age=86400"
    assert resp.headers["x-content-type-options"] == "nosniff"
    # Not eligible for merchandise -> nothing, even for a published product.
    for user in ("diji_cs_ab", "no_relationship", "diji_bp"):
        assert client_factory(user).get(url).status_code == 404
    publish(admin, product["id"], "unpublish")
    assert customer.get(url).status_code == 404
    assert customer.get(f"/api/v1/merchandise/catalogue/images/{uuid.uuid4()}").status_code == 404


def test_catalogue_images_and_client_documents_use_separate_stores(settings):
    from app.services.content_storage import (
        get_document_storage,
        get_merchandise_artwork_storage,
        get_merchandise_image_storage,
    )

    roots = {
        s._root().resolve()
        for s in (
            get_merchandise_image_storage(settings),
            get_merchandise_artwork_storage(settings),
            get_document_storage(settings),
        )
    }
    assert len(roots) == 3


def test_azure_container_names_must_be_distinct():
    with pytest.raises(ValueError, match="MERCHANDISE_IMAGES_CONTAINER_NAME"):
        Settings(
            content_storage_backend="azure",
            azure_storage_account_name="acct",
            azure_storage_container_name="media",
            merchandise_images_container_name="portal-client-documents",
        ).validate_for_environment()


# --------------------------------------------------------------------------- #
# Customer catalogue + requests (Scenario A)                                  #
# --------------------------------------------------------------------------- #
def test_scenario_a_tshirt_end_to_end(client_factory, seeded, settings, fake):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    upload(admin, product["id"])
    upload(admin, product["id"], png(40, 30), "guide.png", kind="size_guide")
    assert publish(admin, product["id"]).status_code == 200

    customer = As(client_factory, "client_user_a")
    cat = customer.get("/api/v1/merchandise/catalogue").json()
    [shown] = cat["products"]
    assert shown["name"] == "Dijital Team Polo" and shown["status"] == "PUBLISHED"
    assert shown["sizes"] == ["S", "M", "L", "XL"]
    assert [c["name"] for c in shown["colours"]] == ["Navy", "Black"]
    assert shown["measurements"]["L"]["Garment length"] == 72
    assert shown["size_guide"] and len(shown["images"]) == 1
    assert all(v["sku"] is None for v in shown["variants"])  # no internal refs for customers
    assert customer.get(shown["images"][0]["url"]).status_code == 200
    assert customer.get(shown["size_guide"]["url"]).status_code == 200

    unavailable = variant(shown, "XL", "Black")
    resp = submit(customer, request_body(seeded["clients"]["a"].id, shown, unavailable))
    assert resp.status_code == 409 and "unavailable" in resp.json()["detail"]

    chosen = variant(shown, "M", "Navy")
    resp = submit(customer, request_body(seeded["clients"]["a"].id, shown, chosen))
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["status"] == "RECORDED_ONLY" and out["item_label"] == "Branded Merchandise"
    assert out["product_snapshot"]["product_name"] == "Dijital Team Polo"
    assert out["product_snapshot"]["variant_label"] == "M / Navy"
    assert "HubSpot submission is disabled" in out["message"]

    row = seeded["db"].query(MerchandiseRequest).one()
    assert row.product_id == uuid.UUID(shown["id"]) and row.variant_id == uuid.UUID(chosen["id"])
    assert row.quantity == 3 and row.comment == "Deliver to reception"
    assert row.product_snapshot["measurements_cm"] == {
        "Chest width (garment, flat)": 51,
        "Shoulder width": 44,
        "Garment length": 70,
    }

    draft = fake.created[0]
    # v2.25.0 subject format: "Merchandise Request - {ref} - {item} ({client})"
    assert "Merchandise Request" in draft.subject
    assert "Dijital Team Polo" in draft.subject
    assert "Acme Corp" in draft.subject
    # v2.25.0 content format: REQUEST DETAILS / ORDER / BRANDING sections
    for fragment in (
        "REQUEST DETAILS",
        "Dijital Team Polo",  # product_name in ORDER section
        "Size:",
        "Colour:",
        "Quantity:     3",
        "Deliver to reception",
        "Acme Corp",
    ):
        assert fragment in draft.content, fragment
    assert "http" not in draft.content and "blob" not in draft.content.lower()

    log = admin.get("/api/v1/admin/merchandise-requests").json()["items"][0]
    assert log["product_snapshot"]["size"] == "M" and log["product_snapshot"]["colour"] == "Navy"
    assert log["quantity"] == 3 and log["client_name"] == "Acme Corp"
    audit = [e for e in seeded["db"].query(AuditEvent).all() if e.action == "merchandise_request.recorded"]
    assert audit and audit[0].details["product"] == "Dijital Team Polo"


def test_scenario_b_umbrella_without_options(client_factory, seeded, settings, fake):
    admin = As(client_factory, "admin")
    p = create(
        admin,
        name="Golf umbrella",
        product_type="Umbrella",
        measurement_fields=["Open diameter", "Closed length"],
        measurements={"": {"Open diameter": 130, "Closed length": 95}},
    )
    assert p["sizes"] == [] and p["colours"] == []
    p = admin.put(f"{ADMIN}/products/{p['id']}/variants", json={"variants": [{}]}).json()
    assert [(v["size"], v["colour"]) for v in p["variants"]] == [("", "")]
    assert publish(admin, p["id"]).status_code == 200
    shown = As(client_factory, "client_user_a").get("/api/v1/merchandise/catalogue").json()["products"][0]
    resp = submit(
        As(client_factory, "client_user_a"), request_body(seeded["clients"]["a"].id, shown, shown["variants"][0])
    )
    assert resp.status_code == 201, resp.text
    snap = resp.json()["product_snapshot"]
    assert snap["variant_label"] == "Standard" and snap["size"] is None and snap["colour"] is None
    assert snap["measurements_cm"] == {"Open diameter": 130, "Closed length": 95}
    assert "Open diameter: 130 cm" in fake.created[0].content


def test_colour_only_product_and_cap_measurements(client_factory, seeded, settings):
    admin = As(client_factory, "admin")
    pen = create(admin, name="Branded pen", product_type="Pen", colours=[{"name": "Blue"}, {"name": "Silver"}])
    resp = admin.put(
        f"{ADMIN}/products/{pen['id']}/variants", json={"variants": [{"colour": "Blue"}, {"colour": "Silver"}]}
    )
    assert resp.status_code == 200 and {v["colour"] for v in resp.json()["variants"]} == {"Blue", "Silver"}
    assert (
        admin.put(
            f"{ADMIN}/products/{pen['id']}/variants", json={"variants": [{"size": "M", "colour": "Blue"}]}
        ).status_code
        == 422
    )
    cap = create(
        admin,
        name="Cap",
        product_type="Cap",
        sizes=["One size"],
        measurement_fields=["Head circumference"],
        measurements={"One size": {"Head circumference": 58}},
        size_note="Adjustable strap",
    )
    assert cap["size_note"] == "Adjustable strap" and cap["measurement_fields"] == ["Head circumference"]


def test_request_selection_is_revalidated_at_submission(client_factory, seeded, settings, fake):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    publish(admin, product["id"])
    customer = As(client_factory, "client_user_a")
    shown = customer.get("/api/v1/merchandise/catalogue").json()["products"][0]
    chosen = variant(shown, "L", "Navy")
    a = seeded["clients"]["a"].id

    # Variant marked unavailable after the page loaded.
    variants = [
        {k: v for k, v in x.items() if k != "in_use"}
        for x in admin.get(f"{ADMIN}/products/{product['id']}").json()["variants"]
    ]
    for v in variants:
        if v["id"] == chosen["id"]:
            v["is_available"] = False
    admin.put(f"{ADMIN}/products/{product['id']}/variants", json={"variants": variants})
    assert submit(customer, request_body(a, shown, chosen)).status_code == 409

    # A variant id from another product, or a missing selection.
    other = tshirt(admin)
    resp = submit(customer, request_body(a, shown, variant(other, "M", "Navy")))
    assert resp.status_code == 409
    body = request_body(a, shown, variant(shown, "M", "Navy"))
    body.pop("variant_id")
    assert submit(customer, body).status_code == 422

    # Product made unavailable / unpublished.
    admin.patch(f"{ADMIN}/products/{product['id']}", json={"is_available": False})
    assert submit(customer, request_body(a, shown, variant(shown, "M", "Navy"))).status_code == 409
    admin.patch(f"{ADMIN}/products/{product['id']}", json={"is_available": True})
    publish(admin, product["id"], "unpublish")
    assert customer.get("/api/v1/merchandise/catalogue").json()["products"] == []
    assert submit(customer, request_body(a, shown, variant(shown, "M", "Navy"))).status_code == 409
    assert seeded["db"].query(MerchandiseRequest).count() == 0 and fake.created == []


def test_branded_fields_are_refused_for_other_categories(client_factory, seeded, settings, fake):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    publish(admin, product["id"])
    body = request_body(seeded["clients"]["a"].id, product, variant(product, "M", "Navy"))
    body["item_key"] = "gift_hamper"
    assert submit(As(client_factory, "client_user_a"), body).status_code == 422


def test_cross_client_and_ineligible_requests_are_refused(client_factory, seeded, settings, fake):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    publish(admin, product["id"])
    body = request_body(seeded["clients"]["b"].id, product, variant(product, "M", "Navy"))
    assert submit(As(client_factory, "client_user_a"), body).status_code == 404
    body = request_body(seeded["clients"]["a"].id, product, variant(product, "M", "Navy"))
    for user in ("admin", "diji_cs_ab", "no_relationship"):
        assert submit(client_factory(user), body).status_code == 404
    assert seeded["db"].query(MerchandiseRequest).count() == 0


def test_idempotent_replay_survives_later_catalogue_changes(client_factory, seeded, settings, fake):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    publish(admin, product["id"])
    customer = As(client_factory, "client_user_a")
    key = uuid.uuid4()
    body = request_body(seeded["clients"]["a"].id, product, variant(product, "M", "Navy"), key=key)
    assert submit(customer, body).status_code == 201
    publish(admin, product["id"], "unpublish")
    replay = submit(customer, body)
    assert replay.status_code == 200 and replay.json()["product_snapshot"]["variant_label"] == "M / Navy"
    other = {**body, "variant_id": variant(product, "L", "Navy")["id"]}
    publish(admin, product["id"])
    assert submit(customer, other).status_code == 409  # same key, different request
    assert seeded["db"].query(MerchandiseRequest).count() == 1 and len(fake.created) == 1


def test_snapshot_and_history_survive_rename_and_archive(client_factory, seeded, settings, fake):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    publish(admin, product["id"])
    body = request_body(seeded["clients"]["a"].id, product, variant(product, "M", "Navy"))
    assert submit(As(client_factory, "client_user_a"), body).status_code == 201
    admin.patch(f"{ADMIN}/products/{product['id']}", json={"name": "Renamed polo"})
    # A requested variant cannot be removed, nor have its options changed.
    remaining = [
        {k: v for k, v in x.items() if k != "in_use"}
        for x in admin.get(f"{ADMIN}/products/{product['id']}").json()["variants"]
        if not (x["size"] == "M" and x["colour"] == "Navy")
    ]
    assert admin.put(f"{ADMIN}/products/{product['id']}/variants", json={"variants": remaining}).status_code == 409
    detail = admin.get(f"{ADMIN}/products/{product['id']}").json()
    assert detail["request_count"] == 1 and variant(detail, "M", "Navy")["in_use"] is True
    assert publish(admin, product["id"], "archive").status_code == 200
    log = admin.get("/api/v1/admin/merchandise-requests").json()["items"][0]
    assert log["product_snapshot"]["product_name"] == "Dijital Team Polo"
    assert seeded["db"].query(MerchandiseRequest).count() == 1
    assert seeded["db"].query(MerchandiseProduct).count() == 1


def test_existing_categories_work_without_any_published_product(client_factory, seeded, settings, fake):
    customer = As(client_factory, "client_user_a")
    a = str(seeded["clients"]["a"].id)
    when = (datetime.now(UTC).date() + timedelta(days=7)).isoformat()
    bodies = [
        {"item_key": "gift_voucher", "details": {"value": 50, "message": "Thanks", "delivery_date": when}},
        {"item_key": "gift_hamper", "details": {"value": 80.5, "message": "Congrats"}},
        {"item_key": "wellness_pack", "quantity": 4, "comment": "Fragile"},
        {"item_key": "other", "custom_item_name": "Umbrellas", "comment": "Twenty navy umbrellas please"},
    ]
    for extra in bodies:
        resp = submit(customer, {"client_id": a, "idempotency_key": str(uuid.uuid4()), **extra})
        assert resp.status_code == 201, (extra, resp.text)
    assert seeded["db"].query(MerchandiseRequest).count() == 4
    # Branded Merchandise with nothing published is simply refused, not converted.
    body = {"client_id": a, "item_key": "branded_merchandise", "idempotency_key": str(uuid.uuid4())}
    assert submit(customer, body).status_code == 422
    assert seeded["db"].query(MerchandiseRequest).count() == 4


# --------------------------------------------------------------------------- #
# View-As                                                                     #
# --------------------------------------------------------------------------- #
def test_view_as_can_browse_products_and_images_but_never_submit(client_factory, seeded, settings, fake):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    image_url = upload(admin, product["id"]).json()["images"][0]["url"]
    publish(admin, product["id"])
    # A View-As operator WITHOUT catalogue rights: images resolve through the
    # previewed customer's eligibility, not through Management access.
    grant(seeded, "diji_cs_ab", "impersonation.use")
    operator = As(client_factory, "diji_cs_ab")
    assert operator.get(image_url).status_code == 404  # on their own: nothing
    started = operator.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["client_user_a"].id), "reason": "QA"},
    )
    assert started.status_code in (200, 201), started.text
    headers = {"X-View-As-Session": started.json()["session_key"]}
    cat = operator.get("/api/v1/merchandise/catalogue", headers=headers).json()
    assert cat["read_only"] is True and [p["name"] for p in cat["products"]] == ["Dijital Team Polo"]
    assert operator.get(image_url, headers=headers).status_code == 200
    body = request_body(seeded["clients"]["a"].id, product, variant(product, "M", "Navy"))
    assert submit(operator, body, headers).status_code == 403
    files = {"file": ("logo.png", png(), "image/png")}
    art = operator.post(
        "/api/v1/merchandise/artwork",
        files=files,
        data={"client_id": str(seeded["clients"]["a"].id)},
        headers=headers,
    )
    assert art.status_code == 403
    assert operator.get(f"{ADMIN}/products", headers=headers).status_code == 403
    assert publish(admin, product["id"], "unpublish").status_code == 200  # no View-As header: allowed
    assert seeded["db"].query(MerchandiseRequest).count() == 0 and fake.created == []


def test_catalogue_writes_are_refused_during_view_as(client_factory, seeded, settings):
    admin = As(client_factory, "admin")
    product = create(admin)
    key = admin.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["client_user_a"].id), "reason": "QA"},
    ).json()["session_key"]
    headers = {"X-View-As-Session": key}
    assert (
        admin.post(f"{ADMIN}/products", json={"name": "Cap", "product_type": "Cap"}, headers=headers).status_code
        == 403
    )
    assert (
        admin.patch(f"{ADMIN}/products/{product['id']}", json={"name": "Hat"}, headers=headers).status_code == 403
    )
    assert (
        admin.post(
            f"{ADMIN}/products/{product['id']}/status", json={"action": "archive"}, headers=headers
        ).status_code
        == 403
    )


def test_management_form_preview_lists_published_products_only(client_factory, seeded, settings):
    admin = As(client_factory, "admin")
    draft = create(admin, name="Draft cap", product_type="Cap")
    live = tshirt(admin)
    publish(admin, live["id"])
    preview = admin.get("/api/v1/admin/merchandise-requests/form-preview").json()
    assert [p["name"] for p in preview["products"]] == ["Dijital Team Polo"]
    assert preview["read_only"] is True and preview["eligible_clients"] == []
    single = admin.get(f"{ADMIN}/preview?product_id={draft['id']}").json()
    assert [p["status"] for p in single] == ["DRAFT"]


# --------------------------------------------------------------------------- #
# Customer artwork                                                            #
# --------------------------------------------------------------------------- #
def _artwork(c, client_id, body=None, name="logo.png", ctype="image/png"):
    return c.post(
        "/api/v1/merchandise/artwork",
        files={"file": (name, body if body is not None else png(), ctype)},
        data={"client_id": str(client_id)},
    )


def test_artwork_upload_attach_and_staff_download(client_factory, seeded, settings, fake, tmp_path):
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    publish(admin, product["id"])
    customer = As(client_factory, "client_user_a")
    a = seeded["clients"]["a"].id
    art = _artwork(customer, a)
    assert art.status_code == 201, art.text
    art = art.json()
    assert art["original_filename"] == "logo.png" and art["content_type"] == "image/png"
    body = request_body(a, product, variant(product, "M", "Navy"), artwork_id=art["id"])
    resp = submit(customer, body)
    assert resp.status_code == 201, resp.text
    assert resp.json()["artwork"]["id"] == art["id"]
    row = seeded["db"].query(MerchandiseRequestArtwork).one()
    assert row.request_id == seeded["db"].query(MerchandiseRequest).one().id
    content = fake.created[0].content
    assert "logo.png" in content and "Management → Merchandise Requests" in content
    assert "http" not in content and row.storage_object_name not in content

    req_id = resp.json()["id"]
    log = admin.get("/api/v1/admin/merchandise-requests").json()["items"][0]
    assert log["artwork"]["original_filename"] == "logo.png"
    dl = admin.get(f"/api/v1/admin/merchandise-requests/{req_id}/artwork")
    assert dl.status_code == 200 and dl.content == png()
    assert dl.headers["content-disposition"].startswith("attachment;")
    assert dl.headers["cache-control"] == "private, no-store"
    # Never through the catalogue image endpoint, never for customers.
    assert customer.get(f"/api/v1/merchandise/catalogue/images/{art['id']}").status_code == 404
    assert customer.get(f"/api/v1/admin/merchandise-requests/{req_id}/artwork").status_code == 403
    # Already attached: cannot be re-used for another request or deleted.
    again = request_body(a, product, variant(product, "L", "Navy"), artwork_id=art["id"])
    assert submit(customer, again).status_code == 422
    assert customer.delete(f"/api/v1/merchandise/artwork/{art['id']}").status_code == 404


@pytest.mark.parametrize(
    ("body", "name", "ctype"),
    [
        (b"MZ\x90\x00 fake exe", "logo.exe", "application/octet-stream"),
        (b"MZ\x90\x00 fake exe", "logo.png", "image/png"),
        (png(), "logo.pdf", "application/pdf"),  # extension does not match content
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "logo.svg", "image/svg+xml"),
        (b"%PDF-1.4 truncated", "brief.pdf", "application/pdf"),
    ],
)
def test_invalid_artwork_is_rejected(client_factory, seeded, settings, body, name, ctype):
    resp = _artwork(As(client_factory, "client_user_a"), seeded["clients"]["a"].id, body, name, ctype)
    assert resp.status_code == 400
    assert seeded["db"].query(MerchandiseRequestArtwork).count() == 0


def test_artwork_limits_and_isolation(client_factory, seeded, settings, fake):
    a, b = seeded["clients"]["a"].id, seeded["clients"]["b"].id
    customer = As(client_factory, "client_user_a")
    assert _artwork(customer, a, b"\x89PNG\r\n\x1a\n" + b"\0" * 200_000).status_code == 413
    assert _artwork(customer, b).status_code == 404  # not the user's client
    assert _artwork(As(client_factory, "admin"), a).status_code == 404  # no customer relationship
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    assert _artwork(customer, a, pdf, "brief.pdf", "application/pdf").status_code == 201
    mine = _artwork(customer, a).json()
    # Another user's artwork can never be attached.
    admin = As(client_factory, "admin")
    product = tshirt(admin)
    publish(admin, product["id"])
    body = request_body(a, product, variant(product, "M", "Navy"), artwork_id=mine["id"])
    assert submit(As(client_factory, "manager_wide_a"), body).status_code == 422
    # Artwork only applies to Branded Merchandise.
    hamper = {
        "client_id": str(a),
        "item_key": "gift_hamper",
        "artwork_id": mine["id"],
        "idempotency_key": str(uuid.uuid4()),
    }
    assert submit(customer, hamper).status_code == 422
    # Uploader may remove an unattached file.
    assert customer.delete(f"/api/v1/merchandise/artwork/{mine['id']}").status_code == 204


def test_orphaned_artwork_is_swept(client_factory, seeded, settings, tmp_path):
    customer = As(client_factory, "client_user_a")
    a = seeded["clients"]["a"].id
    old = _artwork(customer, a).json()
    row = seeded["db"].get(MerchandiseRequestArtwork, uuid.UUID(old["id"]))
    row.created_at = datetime.now(UTC) - timedelta(hours=settings.merchandise_artwork_orphan_hours + 1)
    seeded["db"].commit()
    _artwork(customer, a)
    ids = {r.id for r in seeded["db"].query(MerchandiseRequestArtwork).all()}
    assert uuid.UUID(old["id"]) not in ids and len(ids) == 1
    assert len(list((tmp_path / "artwork").iterdir())) == 1


def test_unattached_artwork_per_user_is_capped(client_factory, seeded, settings):
    customer = As(client_factory, "client_user_a")
    a = seeded["clients"]["a"].id
    for _ in range(10):
        assert _artwork(customer, a).status_code == 201
    assert _artwork(customer, a).status_code == 429


def test_variant_rows_are_unique_per_product(client_factory, seeded, settings):
    from sqlalchemy.exc import IntegrityError

    admin = As(client_factory, "admin")
    product = tshirt(admin)
    db = seeded["db"]
    db.add(MerchandiseVariant(product_id=uuid.UUID(product["id"]), size="M", colour="Navy"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
