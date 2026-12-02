"""add admin flag to access links

Revision ID: 0011_add_access_admin
Revises: 0010_add_host_ca_name
"""

from alembic import op
import sqlalchemy as sa


revision = "0011_add_access_admin"
down_revision = "0010_add_host_ca_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("access_links", sa.Column("admin", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("access_links", "admin")
