"""
Synthetic examples for the Help Centre screenshots.

Uses the portal's own API with the seeded test identities, so every normal
validation applies. Refuses anything except a loopback API in the dev
environment with HubSpot turned off. It never calls a send, sync, directory
refresh or delivery endpoint. Run once, against a new database:

    python database/seed/seed_help_examples.py http://127.0.0.1:8010
"""
import json
import sys
import urllib.request
import uuid
from urllib.parse import urlsplit

ADMIN = "admin@dijitalteam.example"
CUSTOMER = "client.user.a@acme.example"
BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8010"
PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
)


def call(method: str, path: str, user: str = ADMIN, body: dict | None = None, form: dict | None = None):
    headers = {"X-Dev-User-Email": user}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    elif form is not None:
        boundary = uuid.uuid4().hex
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
            for k, v in form.items()
        ]
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="example.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n".encode() + PDF + f"\r\n--{boundary}--\r\n".encode()
        )
        data, headers["Content-Type"] = b"".join(parts), f"multipart/form-data; boundary={boundary}"
    request = urllib.request.Request(f"{BASE}/api/v1{path}", data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - loopback only, checked below
        raw = response.read()
    return json.loads(raw) if raw else None


def main() -> None:
    if urlsplit(BASE).hostname not in {"127.0.0.1", "localhost"}:
        raise SystemExit("Refusing: the API must be on this computer.")
    if call("GET", "/version")["environment"] != "dev":
        raise SystemExit("Refusing: the API is not a dev environment.")
    catalogue = call("GET", "/merchandise/catalogue", CUSTOMER)
    if catalogue["ticket_mode"] != "null":
        raise SystemExit("Refusing: HubSpot must be turned off.")
    if call("GET", "/admin/merchandise-catalogue/products")["total"]:
        raise SystemExit("Refusing: examples already exist. Use a new database.")

    for client in call("GET", "/admin/client-documents/clients")[:2]:
        for title in ("Company overview", "Employee benefits guide"):
            call("POST", "/admin/client-documents", form={
                "client_id": client["id"], "title": title, "description": f"Example brochure for {client['name']}.",
            })

    ids = []
    for name, kind, sizes in (
        ("Classic T-shirt", "T-shirt", ["S", "M", "L"]),
        ("Everyday Hoodie", "Hoodie", ["M", "L"]),
        ("Travel Mug", "Drinkware", []),
    ):
        colours = [{"name": "Navy", "hex": "#1F3A5F"}, {"name": "White", "hex": "#FFFFFF"}]
        product = call("POST", "/admin/merchandise-catalogue/products", body={
            "name": name, "product_type": kind, "description": f"Example {name.lower()} for your team.",
            "sizes": sizes, "colours": colours,
        })
        path = f"/admin/merchandise-catalogue/products/{product['id']}"
        call("PUT", f"{path}/variants", body={"variants": [
            {"size": s, "colour": c["name"], "is_available": True} for s in (sizes or [""]) for c in colours
        ]})
        if name != "Travel Mug":  # one draft, so the statuses can be compared
            call("POST", f"{path}/status", body={"action": "publish"})
            ids.append(product["id"])

    catalogue = call("GET", "/merchandise/catalogue", CUSTOMER)
    client_id = catalogue["eligible_clients"][0]["id"]
    shirt = next(p for p in catalogue["products"] if p["id"] == ids[0])
    examples = (
        {"item_key": "branded_merchandise", "quantity": 5, "product_id": shirt["id"],
         "variant_id": shirt["variants"][0]["id"], "comment": "For our new starters."},
        {"item_key": "gift_voucher", "quantity": 2, "details": {"value": "50.00"}},
        {"item_key": "gift_hamper", "quantity": 1, "comment": "Thank you gift."},
    )
    for example in examples:
        call("POST", "/merchandise/requests", CUSTOMER, {
            "client_id": client_id, "idempotency_key": str(uuid.uuid4()), **example,
        })

    # Replaces the default mailbox. Saving the setting does not send anything.
    call("PUT", "/admin/merchandise-requests/notification-config", body={"recipients": ["merchandise@dijitalteam.example"]})

    # Adding an invitation never sends it.
    call("POST", "/admin/invitations", body={"email": "manager.wide.a@acme.example"})
    print("Help examples created.")


if __name__ == "__main__":
    main()
