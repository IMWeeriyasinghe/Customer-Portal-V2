"""
Single source of truth for reading a Client's Dijital Team / Internal
Bench / external / needs-review classification (UAT Round 3). Every
consumer (Assigned Team rows/detail, Leave, filters/comboboxes, dashboard
aggregates, exports, Admin views, Analytics, View-As) must read the
classification through this module rather than re-deriving it from
Client.name or Client.is_internal_bench directly, so a label disagreement
between two surfaces is structurally impossible.
"""
from typing import Literal

from app.models.client import Client

ClientClassification = Literal["dijital_team", "internal_bench", "external", "needs_review"]

VALID_CLASSIFICATIONS: tuple[ClientClassification, ...] = (
    "dijital_team",
    "internal_bench",
    "external",
    "needs_review",
)


def classify_client(client: Client) -> ClientClassification:
    value = client.classification
    if value in VALID_CLASSIFICATIONS:
        return value  # type: ignore[return-value]
    # Defensive fallback only - every row is written through
    # app/repositories/clients.py, which always sets a valid value.
    return "internal_bench" if client.is_internal_bench else "external"


__all__ = ["VALID_CLASSIFICATIONS", "ClientClassification", "classify_client"]
