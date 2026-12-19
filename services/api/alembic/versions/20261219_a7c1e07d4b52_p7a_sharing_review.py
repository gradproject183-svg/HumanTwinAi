"""p7a sharing review

Dietitian accounts and share codes, shared scopes, and the checked revision of a review (FR36, FR37).

Revision ID: a7c1e07d4b52
Revises: 5a9bc751e96e
Create Date: 2026-12-19 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'a7c1e07d4b52'
down_revision: str | None = '5a9bc751e96e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('dietitian', sa.Column('user_id', sa.UUID(), nullable=True))
    op.add_column('dietitian', sa.Column('share_code', sa.String(length=16), nullable=True))
    op.create_unique_constraint(op.f('uq_dietitian_user_id'), 'dietitian', ['user_id'])
    op.create_unique_constraint(op.f('uq_dietitian_share_code'), 'dietitian', ['share_code'])
    op.create_foreign_key(op.f('fk_dietitian_user_id_user'), 'dietitian', 'user', ['user_id'], ['user_id'], ondelete='SET NULL')
    op.add_column('sharing_permission', sa.Column('scopes', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.create_index('uq_sharing_permission_active', 'sharing_permission', ['user_id', 'dietitian_id'], unique=True, postgresql_where=sa.text("status = 'active'"))
    op.create_index('ix_sharing_permission_dietitian_id', 'sharing_permission', ['dietitian_id'], unique=False)
    op.add_column('professional_review', sa.Column('revision', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('professional_review', sa.Column('revision_state_id', sa.UUID(), nullable=True))
    op.add_column('professional_review', sa.Column('attempts', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_foreign_key(op.f('fk_professional_review_revision_state_id_twin_state'), 'professional_review', 'twin_state', ['revision_state_id'], ['state_id'])


def downgrade() -> None:
    op.drop_constraint(op.f('fk_professional_review_revision_state_id_twin_state'), 'professional_review', type_='foreignkey')
    op.drop_column('professional_review', 'attempts')
    op.drop_column('professional_review', 'revision_state_id')
    op.drop_column('professional_review', 'revision')
    op.drop_index('ix_sharing_permission_dietitian_id', table_name='sharing_permission')
    op.drop_index('uq_sharing_permission_active', table_name='sharing_permission', postgresql_where=sa.text("status = 'active'"))
    op.drop_column('sharing_permission', 'scopes')
    op.drop_constraint(op.f('fk_dietitian_user_id_user'), 'dietitian', type_='foreignkey')
    op.drop_constraint(op.f('uq_dietitian_share_code'), 'dietitian', type_='unique')
    op.drop_constraint(op.f('uq_dietitian_user_id'), 'dietitian', type_='unique')
    op.drop_column('dietitian', 'share_code')
    op.drop_column('dietitian', 'user_id')
