"""Give every existing organization an admin: its earliest active reviewer, if it has none.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    orgs = conn.execute(sa.text("SELECT DISTINCT org_id FROM users")).scalars().all()
    for org in orgs:
        has_admin = conn.execute(
            sa.text("SELECT 1 FROM users WHERE org_id = :o AND role = 'admin' AND active = :t"), {"o": org, "t": True}
        ).first()
        if has_admin:
            continue
        first = conn.execute(
            sa.text("SELECT id FROM users WHERE org_id = :o AND role = 'reviewer' AND active = :t ORDER BY id LIMIT 1"),
            {"o": org, "t": True},
        ).scalar()
        if first is not None:
            conn.execute(sa.text("UPDATE users SET role = 'admin' WHERE id = :i"), {"i": first})


def downgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE users SET role = 'reviewer' WHERE role = 'admin'"))
