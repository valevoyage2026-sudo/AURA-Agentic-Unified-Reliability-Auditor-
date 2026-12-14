"""Organization logo storage (PNG/JPEG bytes in the database).

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("organizations")}
    if "logo_mime" not in existing:
        op.add_column("organizations", sa.Column("logo_mime", sa.String(32), nullable=True))
    if "logo_data" not in existing:
        op.add_column("organizations", sa.Column("logo_data", sa.LargeBinary, nullable=True))


def downgrade() -> None:
    op.drop_column("organizations", "logo_data")
    op.drop_column("organizations", "logo_mime")
