"""Align Chaat Hub 1's mild Masala Dosa Combo with its other combo."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def update_price(previous, updated):
    dishes = sa.table("dishes", sa.column("id", sa.String), sa.column("data", sa.JSON))
    connection = op.get_bind()
    target = dishes.c.id == "D0020"
    dish = connection.scalar(sa.select(dishes.c.data).where(target))
    if dish and dish["price"] == previous:
        connection.execute(dishes.update().where(target).values(data={**dish, "price": updated}))


def upgrade():
    update_price(286, 343)


def downgrade():
    update_price(343, 286)
