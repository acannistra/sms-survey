"""Add slack_notified_status to survey_sessions

Revision ID: c3e8f1a2b4d6
Revises: a7c4e9b21f03
Create Date: 2026-12-03 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3e8f1a2b4d6'
down_revision: Union[str, None] = 'a7c4e9b21f03'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'survey_sessions',
        sa.Column(
            'slack_notified_status',
            sa.String(length=20),
            nullable=True,
            comment="Last session status posted to Slack, or 'skipped'",
        ),
    )
    # Sessions that exist before this change are not posted to Slack:
    # closed sessions, and open sessions with no activity in the last 24 hours.
    cutoff = sa.func.now() - sa.text("interval '24 hours'")
    if op.get_bind().dialect.name == 'sqlite':
        cutoff = sa.text("datetime('now', '-24 hours')")
    sessions = sa.table(
        'survey_sessions',
        sa.column('slack_notified_status', sa.String),
        sa.column('completed_at', sa.DateTime),
        sa.column('updated_at', sa.DateTime),
    )
    op.execute(
        sessions.update()
        .where(
            sa.or_(
                sessions.c.completed_at.isnot(None),
                sessions.c.updated_at < cutoff,
            )
        )
        .values(slack_notified_status='skipped')
    )


def downgrade() -> None:
    op.drop_column('survey_sessions', 'slack_notified_status')
