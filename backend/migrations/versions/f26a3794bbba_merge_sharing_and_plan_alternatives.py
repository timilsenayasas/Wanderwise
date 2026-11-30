"""merge sharing and plan alternatives

Revision ID: f26a3794bbba
Revises: 79d6e94a8b51, e1f0a43c0dc3
Create Date: 2026-11-30 19:06:03.491200
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f26a3794bbba'
down_revision: Union[str, None] = ('79d6e94a8b51', 'e1f0a43c0dc3')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
