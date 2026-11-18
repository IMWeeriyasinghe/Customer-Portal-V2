"""
Standard merchandise catalogue (v2.17.0) - the single source of truth. The
frontend renders whatever GET /api/v1/merchandise/catalogue returns and never
hardcodes items; the request endpoint validates item keys against this list.

Deliberately not a product-management system: no sizes, colours, prices,
stock or customisation fields (V1 captures those in the free-text details).
The four standard items are the most common requests, not an exhaustive list:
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
    MerchandiseItem("t_shirt", "T-Shirt", "A branded Dijital Team T-shirt for your team."),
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

# Category-specific optional details (v2.19.0) - which MerchandiseDetailsIn
# fields each category accepts. Anything else is rejected (422). Wellness Pack
# and Other take none: no product attributes have been agreed for them.
CATEGORY_DETAIL_FIELDS: dict[str, tuple[str, ...]] = {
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
