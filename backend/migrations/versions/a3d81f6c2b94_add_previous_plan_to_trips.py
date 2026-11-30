"""add previous_plan_json to trips

A14: the plan as it was before the last chat change, stored as JSON so the traveler can undo
that change. Any other change to the plan clears it. Existing trips have nothing to undo.

Revision ID: a3d81f6c2b94
Revises: f26a3794bbba
Create Date: 2026-11-30 20:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a3d81f6c2b94'
down_revision: Union[str, None] = 'f26a3794bbba'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A pre-Alembic database adopted at the baseline gets trips from the current models
    # (see app/db_migrate.py), so the column can already be there.
    columns = {column['name'] for column in sa.inspect(op.get_bind()).get_columns('trips')}
    if 'previous_plan_json' in columns:
        return

    with op.batch_alter_table('trips', schema=None) as batch_op:
        batch_op.add_column(sa.Column('previous_plan_json', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('trips', schema=None) as batch_op:
        batch_op.drop_column('previous_plan_json')
