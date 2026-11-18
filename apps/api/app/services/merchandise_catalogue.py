"""
Standard merchandise catalogue (v2.17.0) - the single source of truth. The
frontend renders whatever GET /api/v1/merchandise/catalogue returns and never
hardcodes items; the request endpoint validates item keys against this list.

Deliberately not a product-management system: no prices, stock or
fulfilment. Since v2.20.0 the first category, Branded Merchandise, is backed
by the Management-maintained product catalogue (app/models/
merchandise_catalogue.py) - the customer picks a published product and one of
its configured variants. The standard categories are the most common requests, not an exhaustive list:
"other" is a flexible custom-request category (v2.17.2) that additionally
requires a custom item name and a meaningful description. An item can be taken
off sale without a deploy via MERCHANDISE_DISABLED_ITEMS (comma-separated keys).
"""
from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True)
class MerchandiseItem:
    key: str
    label: str
    description: str


MERCHANDISE_CATALOGUE: tuple[MerchandiseItem, ...] = (
    MerchandiseItem(
        "branded_merchandise",
        "Branded Merchandise",
        "Branded products such as apparel, caps and promotional items, chosen from the current catalogue.",
    ),
    MerchandiseItem("gift_voucher", "Gift Voucher", "A gift voucher to recognise or reward a team member."),
    MerchandiseItem("gift_hamper", "Gift Hamper", "A curated gift hamper for a celebration or milestone."),
    MerchandiseItem("wellness_pack", "Wellness Pack", "A wellness pack to support team wellbeing."),
    MerchandiseItem(
        "other",
        "Other / Custom Request",
        "Something not listed above - describe what you need and Dijital Team will follow up.",
    ),
)

CUSTOM_ITEM_KEY = "other"
BRANDED_ITEM_KEY = "branded_merchandise"

# Categories no longer offered for NEW requests whose historic rows must stay
# readable exactly as recorded (v2.20.0: "T-Shirt" was replaced by the
# catalogue-backed Branded Merchandise; old t_shirt rows keep their key,
# label and size/colour/design details and are never re-mapped to a product).
RETIRED_ITEMS: tuple[MerchandiseItem, ...] = (
    MerchandiseItem("t_shirt", "T-Shirt", "A branded Dijital Team T-shirt for your team."),
)
ITEM_LABELS: dict[str, str] = {i.key: i.label for i in (*MERCHANDISE_CATALOGUE, *RETIRED_ITEMS)}

# Category-specific optional details (v2.19.0) - which MerchandiseDetailsIn
# fields each category accepts. Anything else is rejected (422). Wellness Pack
# and Other take none: no product attributes have been agreed for them.
CATEGORY_DETAIL_FIELDS: dict[str, tuple[str, ...]] = {
    # Branded Merchandise options come from the product's variant, not from
    # these free-form fields.
    "branded_merchandise": (),
    # Retired (historic rows only - never accepted for a new request).
    "t_shirt": ("size", "colour", "design"),
    "gift_voucher": ("value", "message", "delivery_date"),
    "gift_hamper": ("value", "message", "delivery_date"),
    "wellness_pack": (),
    "other": (),
}
DETAIL_LABELS: dict[str, str] = {
    "size": "Size",
    "colour": "Colour",
    "design": "Design",
    "value": "Value (AUD)",
    "message": "Message",
    "delivery_date": "Delivery date",
}
CUSTOM_DESCRIPTION_MIN_LENGTH = 10
MAX_QUANTITY = 1000


def available_items(settings: Settings) -> list[MerchandiseItem]:
    disabled = {k.strip() for k in settings.merchandise_disabled_items.split(",") if k.strip()}
    return [item for item in MERCHANDISE_CATALOGUE if item.key not in disabled]


def item_by_key(key: str, settings: Settings) -> MerchandiseItem | None:
    return next((item for item in available_items(settings) if item.key == key), None)
