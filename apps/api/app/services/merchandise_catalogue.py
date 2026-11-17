"""
Standard merchandise catalogue (v2.17.0) - the single source of truth. The
frontend renders whatever GET /api/v1/merchandise/catalogue returns and never
hardcodes items; the request endpoint validates item keys against this list.

Deliberately not a product-management system: no sizes, colours, quantities,
prices, stock or customisation (all out of scope for V1). An item can be taken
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
)


def available_items(settings: Settings) -> list[MerchandiseItem]:
    disabled = {k.strip() for k in settings.merchandise_disabled_items.split(",") if k.strip()}
    return [item for item in MERCHANDISE_CATALOGUE if item.key not in disabled]


def item_by_key(key: str, settings: Settings) -> MerchandiseItem | None:
    return next((item for item in available_items(settings) if item.key == key), None)
