"""Create accounts, catalog and orders."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    op.create_table(
        "users", sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("email", sa.String(254), unique=True),
        sa.Column("password", sa.String(256)),
        sa.Column("profile", sa.JSON, nullable=False),
        sa.Column("cart", sa.JSON, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("checkout", sa.JSON),
        sa.Column("chat", sa.JSON, nullable=False),
    )
    op.create_table(
        "restaurants", sa.Column("id", sa.String(8), primary_key=True),
        sa.Column("city", sa.String(32), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_index("ix_restaurants_city", "restaurants", ["city"])
    op.create_table(
        "dishes", sa.Column("id", sa.String(8), primary_key=True),
        sa.Column("restaurant_id", sa.String(8), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_index("ix_dishes_restaurant_id", "dishes", ["restaurant_id"])
    op.create_table(
        "orders", sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_index("ix_orders_user_id", "orders", ["user_id"])


def downgrade():
    for table in ("orders", "dishes", "restaurants", "users"):
        op.drop_table(table)
