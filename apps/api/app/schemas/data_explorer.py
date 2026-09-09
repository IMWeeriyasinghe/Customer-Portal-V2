from typing import Any

from pydantic import BaseModel


class DataExplorerColumnOut(BaseModel):
    """
    One exposed column's presentation metadata. `diagnostic=True` marks an
    internal UUID primary/foreign key surfaced for troubleshooting only -
    the frontend should visually de-emphasize it, never treat it as a
    business identifier. `label` is the human-facing column name the
    frontend must display instead of the raw attribute key (e.g.
    "BambooHR ID" for bamboo_employee_id, "Employee Number" for
    employee_number) - never guessed/derived by the frontend itself.
    """

    key: str
    label: str
    diagnostic: bool = False
    # Every allowlisted column maps to a real model attribute, so the
    # server can safely ORDER BY it; the frontend renders a clickable
    # header only where this is True.
    sortable: bool = True


class DataExplorerTableOut(BaseModel):
    key: str
    label: str


class DataExplorerTablesOut(BaseModel):
    tables: list[DataExplorerTableOut]


class DataExplorerRowsOut(BaseModel):
    table: str
    columns: list[DataExplorerColumnOut]
    rows: list[dict[str, Any]]
    total: int
    page: int
    page_size: int
