"""add derived_access_grants, derived_access_suppressions, preassignment provenance, user reconcile state

Approved hybrid derived-access model (BusinessPartner + ClientManager):
* `derived_access_grants` - materialized, provenance-bearing grants produced
  by BambooHR-relationship reconciliation (Reports-To -> BusinessPartner,
  Client Details -> ClientManager). Read additively by
  app/services/scope.py::compute_scope.
* `derived_access_suppressions` - durable admin exceptions; an active
  suppression prevents the next reconciliation from re-deriving the
  matching grant.
* `portal_preassignments` gains conversion provenance (`converted_at`,
  `converted_user_id`, `source`) and a `mode` column (only `ADD` is
  honoured this release; `REPLACE`/`RESTRICT` are reserved, not
  implemented).
* `users` gains throttle state (`derived_access_reconciled_at`,
  `needs_derived_reconcile`) so the per-request narrow reconciliation in
  app/api/deps.py runs only when needed, never on every API call.

Additive only. `client_id`/`employee_id` on `derived_access_grants` are
deliberately plain Uuid columns, not foreign keys - a derived grant must
outlive a purged employee / churned client row and be closed by
reconciliation, never cascade-deleted (mirrors
`portal_preassignments.client_id_hint`).

Revision ID: c1d2e3f4a5b6
Revises: 2f7a3e8f2f3b
Create Date: 2026-08-28 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c1d2e3f4a5b6'
down_revision: Union[str, Sequence[str], None] = '2f7a3e8f2f3b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'derived_access_grants',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('entra_object_id', sa.String(length=64), nullable=False),
        sa.Column('kind', sa.String(length=32), nullable=False),
        sa.Column('client_id', sa.Uuid(), nullable=True),
        sa.Column('employee_id', sa.Uuid(), nullable=True),
        sa.Column('manager_scope', sa.String(length=16), nullable=True),
        sa.Column('status', sa.String(length=16), nullable=False, server_default='ACTIVE'),
        sa.Column('source', sa.String(length=32), nullable=False),
        sa.Column('source_key', sa.String(length=320), nullable=False),
        sa.Column('first_derived_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_verified_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_derived_access_grants_user_id'), 'derived_access_grants', ['user_id'], unique=False
    )
    op.create_index(
        op.f('ix_derived_access_grants_entra_object_id'),
        'derived_access_grants',
        ['entra_object_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_derived_access_grants_source_key'), 'derived_access_grants', ['source_key'], unique=True
    )

    op.create_table(
        'derived_access_suppressions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('suppression_key', sa.String(length=320), nullable=False),
        sa.Column('kind', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('client_id', sa.Uuid(), nullable=True),
        sa.Column('employee_id', sa.Uuid(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('reason', sa.String(length=512), nullable=False),
        sa.Column('suppressed_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('suppressed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('lifted_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('lifted_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['suppressed_by_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['lifted_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_derived_access_suppressions_suppression_key'),
        'derived_access_suppressions', ['suppression_key'], unique=True,
    )
    op.create_index(
        op.f('ix_derived_access_suppressions_user_id'), 'derived_access_suppressions', ['user_id'], unique=False
    )

    op.add_column(
        'portal_preassignments',
        sa.Column('mode', sa.String(length=16), nullable=False, server_default='ADD'),
    )
    op.add_column(
        'portal_preassignments',
        sa.Column('converted_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        'portal_preassignments',
        sa.Column('converted_user_id', sa.Uuid(), nullable=True),
    )
    op.add_column(
        'portal_preassignments',
        sa.Column('source', sa.String(length=32), nullable=False, server_default='ADMIN'),
    )

    op.add_column(
        'users',
        sa.Column('derived_access_reconciled_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        'users',
        sa.Column('needs_derived_reconcile', sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    """Downgrade schema.

    mssql_drop_default=True: SQL Server auto-creates a named DEFAULT
    constraint for every server_default column, and DROP COLUMN fails
    until that constraint is dropped first - Alembic's mssql dialect does
    it for us when told to. A no-op on sqlite/postgres (they drop the
    constraint implicitly), so this doesn't change dev/test behaviour.
    Plain op.drop_column (not batch_alter_table) is used because none of
    these columns participate in a foreign key in the actual schema
    (converted_user_id was added without an FK constraint - see upgrade).
    """
    op.drop_column('users', 'needs_derived_reconcile', mssql_drop_default=True)
    op.drop_column('users', 'derived_access_reconciled_at')

    op.drop_column('portal_preassignments', 'source', mssql_drop_default=True)
    op.drop_column('portal_preassignments', 'converted_user_id')
    op.drop_column('portal_preassignments', 'converted_at')
    op.drop_column('portal_preassignments', 'mode', mssql_drop_default=True)

    op.drop_index(
        op.f('ix_derived_access_suppressions_user_id'), table_name='derived_access_suppressions'
    )
    op.drop_index(
        op.f('ix_derived_access_suppressions_suppression_key'), table_name='derived_access_suppressions'
    )
    op.drop_table('derived_access_suppressions')

    op.drop_index(op.f('ix_derived_access_grants_source_key'), table_name='derived_access_grants')
    op.drop_index(op.f('ix_derived_access_grants_entra_object_id'), table_name='derived_access_grants')
    op.drop_index(op.f('ix_derived_access_grants_user_id'), table_name='derived_access_grants')
    op.drop_table('derived_access_grants')
