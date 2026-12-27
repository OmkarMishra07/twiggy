"""Legacy group-order schema for databases that already applied revision 0003."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_table(
        "group_orders",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("host_id", sa.String(32), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("restaurant_id", sa.String(8), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )


def downgrade():
    op.drop_table("group_orders")
