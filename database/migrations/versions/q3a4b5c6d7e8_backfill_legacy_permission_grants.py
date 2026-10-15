"""backfill legacy access.manage / team_assignments.manage direct grants (2.10.0)

Data-only migration - no schema change. Companion to the application-code
change (deployed in the same release) that moves ``access.manage`` and
``team_assignments.manage`` into the non-grantable set
(``app/models/rbac.py::NON_GRANTABLE_PERMISSIONS``) - stopping NEW direct
grants of either key, via the same zero-blast-radius mechanism
``access_effective.manage`` already used. This migration is the one-time,
backward-looking half of that change: it additively backfills every EXISTING
active direct holder of a legacy key with the narrower keys it already,
functionally, held.

- Every active direct ``team_assignments.manage`` grant -> additionally
  granted (if not already present) ``team_assignments.view``,
  ``team_assignments.manage_assignments``, ``team_assignments.manage_exclusions``.
- Every active direct ``access.manage`` grant -> additionally granted (if not
  already present) the full v2.5.0 granular set plus the new Access Lookup
  key: ``access_users.view``, ``access_users.manage``,
  ``access_relationships.view``, ``access_relationships.manage``,
  ``access_effective.view``, ``preassignments.view``, ``preassignments.manage``,
  ``access_lookup.view``. (``access_effective.manage`` is deliberately
  excluded - non-grantable, Portal-Administrator-only in practice.)

Mirrors ``b1c2d3e4f5a6``'s idempotent shape (check-existing-then-insert-or-
reactivate, exactly like ``grant_permission()``'s own upsert logic against
the ``UNIQUE(user_id, permission_key)`` constraint on
``user_permission_grants``):

- A user who does not yet hold the target key gets a fresh row.
- A user who holds a REVOKED row for the target key gets that row
  reactivated (``revoked_at``/``revoked_by_user_id`` cleared, ``granted_at``
  refreshed) rather than a second, constraint-violating INSERT.
- A user who already holds an ACTIVE row for the target key is left alone
  entirely (true no-op - this migration never overwrites an administrator's
  own, independently-made grant/reason).

Every row this migration itself creates or reactivates is tagged
``granted_by_user_id=NULL`` (system-attributed - the same convention
``ManagerEmployeeAssignment.granted_by_user_id=NULL`` already uses at
conversion time) and a ``reason`` beginning with the exact prefix
``"Automatic migration: translated from legacy "`` - this prefix, combined
with ``granted_by_user_id IS NULL``, is what lets ``downgrade()`` identify
and remove ONLY rows this migration provably produced, never a pre-existing
administrator-created grant (including one for the very same target key that
predates this migration and was left untouched above).

This migration is purely additive - it never touches, revokes, or deletes
any legacy ``access.manage``/``team_assignments.manage`` grant itself. That
grant stays exactly as it is; an eventual narrowing of a specific user's
access is a deliberate, reviewed, manual step per user, not an automated
migration side effect (see the approved v2.10.0 plan, Part 2).

No AuditEvent is written from inside this migration - no migration in this
codebase writes to ``audit_events`` (``AuditEvent.actor_user_id`` is a
non-nullable FK with no established "system actor" convention to borrow).
This one-time bulk translation is documented here and, at deploy time, in
``docs/releases/ENVIRONMENT_RELEASES.md`` instead - this project's established
convention for one-time data migrations.

Revision ID: q3a4b5c6d7e8
Revises: p2f3a4b5c6d7
Create Date: 2026-10-04 00:00:00.000000

"""
import uuid
from datetime import UTC, datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "q3a4b5c6d7e8"
down_revision: Union[str, Sequence[str], None] = "p2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_LEGACY_TEAM_ASSIGNMENTS_MANAGE = "team_assignments.manage"
_LEGACY_ACCESS_MANAGE = "access.manage"

_TEAM_ASSIGNMENTS_TARGETS: tuple[str, ...] = (
    "team_assignments.view",
    "team_assignments.manage_assignments",
    "team_assignments.manage_exclusions",
)
_ACCESS_MANAGE_TARGETS: tuple[str, ...] = (
    "access_users.view",
    "access_users.manage",
    "access_relationships.view",
    "access_relationships.manage",
    "access_effective.view",
    "preassignments.view",
    "preassignments.manage",
    "access_lookup.view",
)

# The exact reason-string prefix that both tags rows this migration creates
# AND lets downgrade() identify them narrowly. Formatted per legacy key, e.g.
# "Automatic migration: translated from legacy team_assignments.manage grant (v2.10.0)".
_REASON_PREFIX = "Automatic migration: translated from legacy "
_REASON_SUFFIX = " grant (v2.10.0)"


def _reason_for(legacy_key: str) -> str:
    return f"{_REASON_PREFIX}{legacy_key}{_REASON_SUFFIX}"


_user_permission_grants = sa.table(
    "user_permission_grants",
    sa.column("id", sa.Uuid()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
    sa.column("user_id", sa.Uuid()),
    sa.column("permission_key", sa.String()),
    sa.column("granted_by_user_id", sa.Uuid()),
    sa.column("granted_at", sa.DateTime(timezone=True)),
    sa.column("revoked_by_user_id", sa.Uuid()),
    sa.column("revoked_at", sa.DateTime(timezone=True)),
    sa.column("reason", sa.String()),
)


def _backfill_for_legacy_key(conn, legacy_key: str, target_keys: tuple[str, ...], now: datetime) -> None:
    active_holder_ids = {
        row[0]
        for row in conn.execute(
            sa.select(_user_permission_grants.c.user_id).where(
                _user_permission_grants.c.permission_key == legacy_key,
                _user_permission_grants.c.revoked_at.is_(None),
            )
        )
    }
    if not active_holder_ids:
        return

    reason = _reason_for(legacy_key)

    for target_key in target_keys:
        existing_rows = {
            row[0]: row[1]
            for row in conn.execute(
                sa.select(
                    _user_permission_grants.c.user_id,
                    _user_permission_grants.c.revoked_at,
                ).where(_user_permission_grants.c.permission_key == target_key)
            )
        }

        to_insert = []
        for user_id in active_holder_ids:
            if user_id not in existing_rows:
                to_insert.append(
                    {
                        "id": uuid.uuid4(),
                        "created_at": now,
                        "updated_at": now,
                        "user_id": user_id,
                        "permission_key": target_key,
                        "granted_by_user_id": None,
                        "granted_at": now,
                        "revoked_by_user_id": None,
                        "revoked_at": None,
                        "reason": reason,
                    }
                )
            elif existing_rows[user_id] is not None:
                # A REVOKED row exists for this (user_id, target_key) pair -
                # reactivate it rather than violate the UNIQUE constraint
                # with a second INSERT. Re-tag with this migration's own
                # attribution/reason so the row is identifiably ours for
                # downgrade() - matches the "insert-or-reactivate" upsert
                # contract grant_permission() itself follows.
                conn.execute(
                    _user_permission_grants.update()
                    .where(
                        _user_permission_grants.c.user_id == user_id,
                        _user_permission_grants.c.permission_key == target_key,
                    )
                    .values(
                        granted_by_user_id=None,
                        granted_at=now,
                        revoked_by_user_id=None,
                        revoked_at=None,
                        reason=reason,
                        updated_at=now,
                    )
                )
            # else: an ACTIVE row already exists for this pair - true no-op,
            # never overwritten (could be an administrator's own grant with
            # its own reason, including for a key that happens to coincide
            # with one of our targets).

        if to_insert:
            op.bulk_insert(_user_permission_grants, to_insert)


def upgrade() -> None:
    conn = op.get_bind()
    now = datetime.now(UTC)
    _backfill_for_legacy_key(conn, _LEGACY_TEAM_ASSIGNMENTS_MANAGE, _TEAM_ASSIGNMENTS_TARGETS, now)
    _backfill_for_legacy_key(conn, _LEGACY_ACCESS_MANAGE, _ACCESS_MANAGE_TARGETS, now)


def downgrade() -> None:
    # Removes ONLY rows this migration provably produced: granted_by_user_id
    # IS NULL AND reason starts with this migration's own exact prefix AND
    # the permission_key is one of the keys this migration ever targets.
    # Never removes a pre-existing administrator-created grant - including
    # one for the same target key, which would carry a different
    # granted_by_user_id and/or a different reason and is therefore excluded
    # by this WHERE clause by construction.
    conn = op.get_bind()
    all_targets = _TEAM_ASSIGNMENTS_TARGETS + _ACCESS_MANAGE_TARGETS
    conn.execute(
        _user_permission_grants.delete().where(
            _user_permission_grants.c.granted_by_user_id.is_(None),
            _user_permission_grants.c.reason.like(f"{_REASON_PREFIX}%{_REASON_SUFFIX}"),
            _user_permission_grants.c.permission_key.in_(all_targets),
        )
    )
