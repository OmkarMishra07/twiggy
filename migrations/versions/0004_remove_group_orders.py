"""Remove the retired group-order table."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.drop_table("group_orders")


def downgrade():
    op.create_table(
        "group_orders",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("host_id", sa.String(32), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("restaurant_id", sa.String(8), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
