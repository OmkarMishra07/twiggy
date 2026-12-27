import math
import os
import re
import time
from secrets import compare_digest, token_urlsafe

from sqlalchemy import select

from twiggy.db import Dish, Order, Restaurant, Session, User
from twiggy.schemas import CITIES, Cart, DishView, Line, Match, OrderView, Preview, Profile, allergen


class CommerceError(ValueError):
    pass


def account(db, user_id, lock=False):
    query = select(User).where(User.id == user_id)
    user = db.scalar(query.with_for_update() if lock else query)
    if user is None:
        raise CommerceError("Account unavailable")
    return user


def compatible(dish, profile):
    if set(map(allergen, dish["allergens"])) & set(profile.allergens):
        return False
    return (
        profile.diet == "nonveg"
        or (profile.diet == "eggetarian" and dish["veg_type"] in ("veg", "egg"))
        or (profile.diet == "veg" and dish["veg_type"] == "veg")
        or (profile.diet == "jain" and dish["veg_type"] == "veg" and dish["jain_friendly"])
    )


def dish_view(dish, restaurant, profile):
    lat, lng = CITIES[profile.city] if profile.lat is None else (profile.lat, profile.lng)
    origin, target = math.radians(lat), math.radians(restaurant["lat"])
    longitude = math.radians(restaurant["lng"] - lng)
    haversine = math.sin((target - origin) / 2)**2 + math.cos(origin) * math.cos(target) * math.sin(longitude / 2)**2
    distance = 6371 * 2 * math.asin(math.sqrt(min(1, haversine)))
    travel = max(4, math.ceil(distance / 25 * 60))
    return DishView(**dish, eta_minutes=dish["prep_minutes"] + travel)


def normalize_dish_query(text):
    return re.sub(r"\b(?:briyani|biriyani|biryanis)\b", "biryani", text.casefold()).strip()


def search(user_id, *, query="", cuisine="", max_price=None, min_rating=0,
           max_eta_minutes=None, veg=None, min_spice=1, max_spice=5, limit=8, exclude_allergens=()):
    with Session() as db:
        profile = Profile(**account(db, user_id).profile)
        pairs = db.execute(select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == profile.city))
        matches = {}
        excluded = set(map(allergen, exclude_allergens))
        price_limit = min(profile.budget, max_price) if max_price is not None else profile.budget
        dish_query = normalize_dish_query(query)
        for dish, restaurant in pairs:
            r, d = restaurant.data, dish.data
            if not r["is_open"] or r["rating"] < min_rating or cuisine.lower() not in r["cuisine"].lower():
                continue
            if dish_query not in normalize_dish_query(d["name"]):
                continue
            if d["price"] > price_limit or not compatible(d, profile) or excluded.intersection(d["allergens"]):
                continue
            if veg is not None and (d["veg_type"] == "veg") != veg:
                continue
            if not min_spice <= d["spice_level"] <= max_spice:
                continue
            item = dish_view(d, r, profile)
            if max_eta_minutes is None or item.eta_minutes <= max_eta_minutes:
                matches.setdefault(restaurant.id, (r, []))[1].append(item)
        ranked = sorted(matches.values(), key=lambda match: (-match[0]["rating"], match[0]["id"]))
        return [Match(**r, dishes=sorted(items, key=lambda item: (-item.rating, item.eta_minutes, item.id))[:5])
                for r, items in ranked[:limit]]


def menu(user_id, restaurant_id):
    with Session() as db:
        profile = Profile(**account(db, user_id).profile)
        restaurant = db.get(Restaurant, restaurant_id)
        if restaurant is None or restaurant.city != profile.city:
            raise CommerceError("Restaurant unavailable in your city")
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id))
        return Match(**restaurant.data, dishes=[dish_view(d.data, restaurant.data, profile)
                                               for d in dishes if compatible(d.data, profile)])


def cart_snapshot(db, user, cart):
    profile = Profile(**user.profile)
    lines = []
    restaurant_ids = set()
    for dish_id, quantity in cart.items():
        dish = db.get(Dish, dish_id)
        if dish is None:
            raise CommerceError("Dish unavailable")
        restaurant = db.get(Restaurant, dish.restaurant_id)
        if restaurant.city != profile.city or not restaurant.data["is_open"]:
            raise CommerceError("Restaurant is closed or outside your city")
        if not compatible(dish.data, profile):
            raise CommerceError("Dish conflicts with your diet or allergens")
        restaurant_ids.add(restaurant.id)
        view = dish_view(dish.data, restaurant.data, profile)
        lines.append(Line(**view.model_dump(), quantity=quantity, restaurant_name=restaurant.data["name"]))
    if len(restaurant_ids) > 1:
        raise CommerceError("Order items must come from one restaurant")
    return Cart(items=lines, total=sum(line.price * line.quantity for line in lines),
                eta_minutes=max((line.eta_minutes for line in lines), default=0), budget=profile.budget)


def view_cart(user_id):
    with Session() as db:
        user = account(db, user_id)
        return cart_snapshot(db, user, user.cart)


def edit_cart(user_id, dish_id, quantity, *, replace=False, remove_dish_id=None, max_total=None,
              max_eta_minutes=None, exclude_allergens=(), additional_dish_ids=(), expected_revision=None):
    with Session.begin() as db:
        user = account(db, user_id, lock=True)
        if expected_revision is not None and user.revision != expected_revision:
            raise CommerceError("Your cart changed. Please review it again.")
        ids = [dish_id, *additional_dish_ids]
        if len(ids) != len(set(ids)) or (additional_dish_ids and quantity == 0):
            raise CommerceError("Select each dish once with a positive quantity.")
        cart = {} if replace else dict(user.cart)
        if remove_dish_id:
            cart.pop(remove_dish_id, None)
        if quantity > 0:
            for item_id in ids:
                cart[item_id] = cart.get(item_id, 0) + quantity
        else:
            cart.pop(dish_id, None)
        if any(not 1 <= count <= 50 for count in cart.values()):
            raise CommerceError("Quantity must be between 1 and 50")
        snapshot = cart_snapshot(db, user, cart)
        limit = min(snapshot.budget, max_total) if max_total is not None else snapshot.budget
        check_limits(snapshot, max_total=limit, max_eta_minutes=max_eta_minutes,
                     exclude_allergens=exclude_allergens)
        if cart != user.cart:
            user.cart = cart
            user.revision += 1
            user.checkout = None
        return snapshot


def check_limits(cart, *, max_total=None, max_eta_minutes=None, exclude_allergens=()):
    if max_total is not None and cart.total > max_total:
        raise CommerceError(f"Cart exceeds the ₹{max_total} budget")
    if max_eta_minutes is not None and cart.eta_minutes > max_eta_minutes:
        raise CommerceError(f"Cart exceeds your {max_eta_minutes}-minute delivery limit")
    excluded = set(map(allergen, exclude_allergens))
    if any(excluded.intersection(map(allergen, line.allergens)) for line in cart.items):
        raise CommerceError("Cart contains an allergen you asked to exclude")


def preview(user_id, **limits):
    with Session.begin() as db:
        user = account(db, user_id, lock=True)
        cart = cart_snapshot(db, user, user.cart)
        if not cart.items:
            raise CommerceError("Cart is empty")
        if cart.total > cart.budget:
            raise CommerceError("Cart exceeds your budget")
        check_limits(cart, **limits)
        confirmation_id = token_urlsafe(32)
        user.checkout = {"id": confirmation_id, "revision": user.revision,
                         "expires": time.time() + 300, "cart": cart.model_dump(mode="json")}
        return Preview(**cart.model_dump(), confirmation_id=confirmation_id, expires_in_seconds=300,
                       requires_high_total_confirmation=cart.total > 2000)


def place(user_id, confirmation_id, confirm_high_total=False):
    with Session.begin() as db:
        user = account(db, user_id, lock=True)
        checkout = user.checkout
        if (not checkout or not compare_digest(checkout["id"], confirmation_id)
                or checkout["expires"] <= time.time() or checkout["revision"] != user.revision):
            raise CommerceError("An active confirmation from preview_order is required")
        cart = cart_snapshot(db, user, user.cart)
        if cart.model_dump(mode="json") != checkout["cart"] or cart.total > cart.budget:
            raise CommerceError("Cart changed. Preview the order again")
        if cart.total > 2000 and not confirm_high_total:
            raise CommerceError("Ask the customer again to approve this total above ₹2,000")
        order = Order(user_id=user_id, data={**cart.model_dump(mode="json"), "placed_at": time.time(),
                                            "address": user.profile["address"], "cancelled": False})
        db.add(order)
        user.checkout = None
        user.cart = {}
        user.revision += 1
        db.flush()
        return order_view(order)


STATUSES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def order_view(order):
    step = max(1, int(os.getenv("ORDER_STEP_SECONDS", "12")))
    elapsed = max(0, time.time() - order.data["placed_at"])
    status = "CANCELLED" if order.data["cancelled"] else STATUSES[min(int(elapsed // step), 4)]
    return OrderView(id=order.id, status=status, **order.data)


def order_action(user_id, order_id, cancel=False):
    with Session.begin() as db:
        query = select(Order).where(Order.id == order_id, Order.user_id == user_id)
        order = db.scalar(query.with_for_update() if cancel else query)
        if order is None:
            raise CommerceError("Order unavailable")
        current = order_view(order)
        if cancel:
            if current.status in ("OUT_FOR_DELIVERY", "DELIVERED"):
                raise CommerceError("This order is too far along to cancel")
            order.data = {**order.data, "cancelled": True}
            return order_view(order)
        return current


def recent_order(user_id):
    with Session() as db:
        orders = db.scalars(select(Order).where(Order.user_id == user_id))
        latest = max((order for order in orders if not order.data["cancelled"]),
                     key=lambda order: order.data["placed_at"], default=None)
        return order_view(latest) if latest else None
