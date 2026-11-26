"""add portal_invitations delivery_status / delivery_reason (separate delivery
lifecycle from the invitation-record `status`)

`status` on ``portal_invitations`` tracks the *invitation record*
(created / ready_to_send / submitted / revoked / accepted / ...).  It does
**not** prove an email left the building: a Graph 202 and the null (no-send)
transport were both previously recorded as "submitted", which reads in the
UI as "Sent" either way. This migration adds a second, authoritative axis -
``delivery_status`` (``not_attempted`` | ``blocked`` | ``disabled`` |
``sent`` | ``failed``) plus a short ``delivery_reason`` - and backfills it
for every existing row from the audit trail, which already recorded which
transport handled each attempt (``invitation.sent`` / ``invitation.resent``
audit details carry ``transport: "graph" | "null"``).

Backfill rule (conservative, evidence-based - never invents a "sent"):
* No attempt ever recorded (``send_attempts == 0``) -> stays
  ``not_attempted`` (the column default).
* The most recent relevant audit event for the invitation is
  ``invitation.sent`` / ``invitation.resent`` with ``transport == "graph"``
  -> ``sent``.
* Same, but ``transport`` is ``"null"`` (or was not recorded, on rows from
  before the transport was captured in the audit details - a build where
  ``MAIL_TRANSPORT`` was never anything but ``null``) -> ``disabled``. This
  is the fix for the exact defect being closed: a null-transport attempt
  must never read as delivered.
* The most recent relevant audit event is ``invitation.blocked_by_policy``
  -> ``blocked``.
* The most recent relevant audit event is ``invitation.send_failed`` ->
  ``failed``.
* No audit trail is disturbed - this only backfills the two new columns.

Revision ID: j6f7a8b9c0d1
Revises: i5e6f7a8b9c0
Create Date: 2026-09-11 00:00:00.000000

"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "j6f7a8b9c0d1"
down_revision: Union[str, Sequence[str], None] = "i5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SENT_ACTIONS = ("invitation.sent", "invitation.resent")
_RELEVANT_ACTIONS = (
    "invitation.sent",
    "invitation.resent",
    "invitation.send_failed",
    "invitation.blocked_by_policy",
)


def upgrade() -> None:
    op.add_column(
        "portal_invitations",
        sa.Column("delivery_status", sa.String(length=16), nullable=False, server_default="not_attempted"),
    )
    op.add_column(
        "portal_invitations",
        sa.Column("delivery_reason", sa.Unicode(length=500), nullable=False, server_default=""),
    )
    op.create_index(
        "ix_portal_invitations_delivery_status", "portal_invitations", ["delivery_status"]
    )

    bind = op.get_bind()
    invitations = bind.execute(
        sa.text("SELECT id, send_attempts FROM portal_invitations")
    ).mappings().all()

    placeholders = ", ".join(f"'{a}'" for a in _RELEVANT_ACTIONS)
    for inv in invitations:
        if not inv["send_attempts"]:
            continue  # no attempt was ever made - stays not_attempted
        audit_row = bind.execute(
            sa.text(
                "SELECT action, details FROM audit_events "
                "WHERE target_type = 'portal_invitation' AND target_id = :tid "
                f"AND action IN ({placeholders}) "
                "ORDER BY created_at DESC"
            ),
            {"tid": str(inv["id"])},
        ).mappings().first()
        if audit_row is None:
            # Attempts were recorded but no matching audit row survives
            # (shouldn't happen post- the audit-on-every-path fix, but stay
            # conservative rather than guessing "sent").
            continue

        raw_details = audit_row["details"]
        if isinstance(raw_details, dict):
            details = raw_details
        else:
            try:
                details = json.loads(raw_details or "{}")
            except (TypeError, ValueError):
                details = {}

        action = audit_row["action"]
        if action in _SENT_ACTIONS:
            transport = str(details.get("transport") or "").strip().lower()
            if transport == "graph":
                delivery_status, delivery_reason = "sent", ""
            else:
                delivery_status = "disabled"
                delivery_reason = (
                    "Email delivery was disabled in this environment (MAIL_TRANSPORT=null) "
                    "when this attempt was recorded; no email was sent."
                )
        elif action == "invitation.blocked_by_policy":
            delivery_status = "blocked"
            delivery_reason = "Blocked by the invitation delivery policy for this environment."
        else:  # invitation.send_failed
            delivery_status = "failed"
            delivery_reason = str(
                details.get("detail")
                or details.get("reason")
                or "The mail transport failed to send this invitation."
            )

        bind.execute(
            sa.text(
                "UPDATE portal_invitations SET delivery_status = :ds, delivery_reason = :dr WHERE id = :id"
            ),
            {"ds": delivery_status, "dr": delivery_reason[:500], "id": inv["id"]},
        )


def downgrade() -> None:
    op.drop_index("ix_portal_invitations_delivery_status", table_name="portal_invitations")
    op.drop_column("portal_invitations", "delivery_reason")
    op.drop_column("portal_invitations", "delivery_status")
