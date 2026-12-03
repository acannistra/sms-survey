"""Add unlinked email_subscribers table

Revision ID: a7c4e9b21f03
Revises: 218dc9a12304
Create Date: 2026-12-03 15:26:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7c4e9b21f03'
down_revision: Union[str, None] = '218dc9a12304'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'email_subscribers',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            'email',
            sa.String(length=255),
            nullable=False,
            comment='Normalized lowercase email address (unlinked from survey responses)',
        ),
        sa.Column(
            'survey_id',
            sa.String(length=100),
            nullable=False,
            comment='Survey identifier where subscriber opted in',
        ),
        sa.Column(
            'subscribed_date',
            sa.Date(),
            nullable=False,
            comment='UTC date of opt-in (date-only to prevent session timing correlation)',
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_email_subscribers_email'),
        'email_subscribers',
        ['email'],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_email_subscribers_email'), table_name='email_subscribers')
    op.drop_table('email_subscribers')
