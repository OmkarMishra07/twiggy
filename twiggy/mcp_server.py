import os
from typing import Annotated
from urllib.parse import urlsplit

import jwt
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl, Field

from twiggy import commerce
from twiggy.auth import verify

PUBLIC_URL = (
    os.getenv("PUBLIC_URL")
    or os.getenv("RENDER_EXTERNAL_URL")
    or "http://localhost:8000"
).rstrip("/")


class BearerVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            return AccessToken(
                token=token, client_id=verify(token), scopes=["commerce"]
            )
        except jwt.InvalidTokenError:
            return None


server = FastMCP(
    "Twiggy",
    stateless_http=True,
    json_response=True,
    token_verifier=BearerVerifier(),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl(PUBLIC_URL),
        resource_server_url=AnyHttpUrl(f"{PUBLIC_URL}/mcp"),
        required_scopes=["commerce"],
        validate_token_resource=False,
    ),
    transport_security=TransportSecuritySettings(
        allowed_hosts=[
            "127.0.0.1:*",
            "localhost:*",
            "127.0.0.1",
            "localhost",
            urlsplit(PUBLIC_URL).netloc,
        ],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*", PUBLIC_URL],
    ),
)


def user_id():
    return get_access_token().client_id


Money = Annotated[int, Field(ge=1, le=100_000)]
Quantity = Annotated[int, Field(ge=0, le=50)]
Spice = Annotated[int, Field(ge=1, le=5)]
Minutes = Annotated[int, Field(ge=1, le=300)]
Allergens = Annotated[list[str], Field(max_length=30)]
DishID = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]


@server.tool()
def search_restaurants(
    query: str = "",
    cuisine: str = "",
    max_price: Money | None = None,
    min_rating: Annotated[float, Field(ge=0, le=5)] = 0,
    max_eta_minutes: Minutes | None = None,
    veg: bool | None = None,
    min_spice: Spice = 1,
    max_spice: Spice = 5,
    limit: Annotated[int, Field(ge=1, le=20)] = 8,
    exclude_allergens: Allergens | None = None,
) -> list[commerce.Match]:
    """Find open restaurants with matching dishes in your city. Query matches dish names. Use get_menu to browse a specific restaurant."""
    return commerce.search(
        user_id(),
        query=query,
        cuisine=cuisine,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        veg=veg,
        min_spice=min_spice,
        max_spice=max_spice,
        limit=limit,
        exclude_allergens=exclude_allergens or (),
    )


@server.tool()
def get_menu(restaurant_id: str) -> commerce.Match:
    """Read a restaurant's profile-compatible menu. Check is_open before ordering. and find available dishes according to user preference suggest him some best ones"""
    return commerce.menu(user_id(), restaurant_id)


@server.tool()
def add_to_cart(
    dish_id: DishID,
    quantity: Quantity = 1,
    replace: bool = False,
    remove_dish_id: DishID | None = None,
    max_total: Money | None = None,
    max_eta_minutes: Minutes | None = None,
    exclude_allergens: Allergens | None = None,
    additional_dish_ids: Annotated[list[DishID], Field(max_length=24)] | None = None,
    expected_revision: int | None = None,
) -> commerce.Cart:
    """Add a quantity. Quantity zero removes the dish. replace clears previous items atomically.
    Additional dishes receive the same quantity in one atomic edit.
    Set remove_dish_id for a swap. Pass max_total when the customer gives an order budget."""
    return commerce.edit_cart(
        user_id(),
        dish_id,
        quantity,
        replace=replace,
        additional_dish_ids=additional_dish_ids or (),
        expected_revision=expected_revision,
        remove_dish_id=remove_dish_id,
        max_total=max_total,
        max_eta_minutes=max_eta_minutes,
        exclude_allergens=exclude_allergens or (),
    )


@server.tool()
def view_cart() -> commerce.Cart:
    """Read the customer's current cart."""
    return commerce.view_cart(user_id())


@server.tool()
def preview_order(
    max_total: Money | None = None,
    max_eta_minutes: Minutes | None = None,
    exclude_allergens: Allergens | None = None,
) -> commerce.Preview:
    """Create a five-minute confirmation ID. Show the items and total and await explicit consent."""
    return commerce.preview(
        user_id(),
        max_total=max_total,
        max_eta_minutes=max_eta_minutes,
        exclude_allergens=exclude_allergens or (),
    )


@server.tool()
def place_order(
    confirmation_id: Annotated[
        str, Field(min_length=20, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    ],
    confirm_high_total: bool = False,
) -> commerce.OrderView:
    """Place the previewed order after customer consent. Above ₹2,000, obtain a second approval."""
    return commerce.place(user_id(), confirmation_id, confirm_high_total)


@server.tool()
def track_order(order_id: str) -> commerce.OrderView:
    """Read an order's current delivery status."""
    return commerce.order_action(user_id(), order_id)


@server.tool()
def cancel_order(order_id: str) -> commerce.OrderView:
    """Cancel an owned order before dispatch. Obtain explicit customer approval first."""
    return commerce.order_action(user_id(), order_id, cancel=True)
