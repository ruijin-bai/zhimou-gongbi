"""Persist mobile image likes and comments; no workflow state changes."""
from alembic import op
import sqlalchemy as sa

revision = '050_image_social'
down_revision = '049_ai_automation_policies'
branch_labels = None
depends_on = None


def upgrade():
    # SQLite startup uses ORM create_all, matching the existing migration convention.
    if op.get_bind().dialect.name == 'sqlite':
        return
    op.create_table('image_likes',
        sa.Column('image_id', sa.Uuid(), sa.ForeignKey('site_images.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True))
    op.create_table('image_comments',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('image_id', sa.Uuid(), sa.ForeignKey('site_images.id', ondelete='CASCADE'), nullable=False),
        sa.Column('author_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('parent_id', sa.Uuid(), sa.ForeignKey('image_comments.id', ondelete='SET NULL')),
        sa.Column('body', sa.Text(), nullable=False), sa.Column('deleted', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_image_comments_image_id', 'image_comments', ['image_id'])


def downgrade():
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_table('image_comments')
        op.drop_table('image_likes')
