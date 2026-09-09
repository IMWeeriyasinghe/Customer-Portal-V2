"""Management-table indexes for the server-driven table standard (2.3.0)

Phase 4 (plan §12) - additive supporting indexes for the sort / filter
columns the Management list endpoints now push to the database instead of
the browser:

  * ix_users_display_name              users(display_name)
  * ix_uca_status_id                   user_client_assignments(status, id)
  * ix_uca_assignment_type             user_client_assignments(assignment_type)
  * ix_mea_status                      manager_employee_assignments(status)
  * ix_pa_display_area                 portal_announcements(display_area)
  * ix_pa_is_active_end_date           portal_announcements(is_active, end_date)
  * ix_pa_sort_order                   portal_announcements(sort_order)
  * ix_portal_preassignments_status    portal_preassignments(status)

All pure CREATE INDEX / DROP INDEX - no column or data change, and a
clean drop on downgrade.

Revision ID: h2b3c4d5e6f7
Revises: h1a2b3c4d5e6
Create Date: 2026-09-09 06:10:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = "h2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "h1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEXES: list[tuple[str, str, list[str]]] = [
    ("ix_users_display_name", "users", ["display_name"]),
    ("ix_uca_status_id", "user_client_assignments", ["status", "id"]),
    ("ix_uca_assignment_type", "user_client_assignments", ["assignment_type"]),
    ("ix_mea_status", "manager_employee_assignments", ["status"]),
    ("ix_pa_display_area", "portal_announcements", ["display_area"]),
    ("ix_pa_is_active_end_date", "portal_announcements", ["is_active", "end_date"]),
    ("ix_pa_sort_order", "portal_announcements", ["sort_order"]),
    ("ix_portal_preassignments_status", "portal_preassignments", ["status"]),
]


def upgrade() -> None:
    for name, table, cols in _INDEXES:
        op.create_index(name, table, cols)


def downgrade() -> None:
    for name, table, _cols in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
