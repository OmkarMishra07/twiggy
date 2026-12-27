import json
from pathlib import Path

from sqlalchemy import select

from twiggy.catalog_expansion import expanded_dishes
from twiggy.db import Dish, Restaurant, Session

DATA = Path(__file__).resolve().parents[1] / "data"


def seed():
    with Session.begin() as db:
        restaurants = list(db.scalars(select(Restaurant.id)))
        if not restaurants:
            for restaurant in json.loads((DATA / "restaurants.json").read_text()):
                restaurants.append(restaurant["id"])
                db.add(Restaurant(id=restaurant["id"], city=restaurant["city"],
                                  data=restaurant))
            db.flush()
            for dish in json.loads((DATA / "dishes.json").read_text()):
                db.add(Dish(id=dish["id"], restaurant_id=dish["restaurant_id"], data=dish))
        existing = set(db.scalars(select(Dish.id)))
        for dish in expanded_dishes(restaurants):
            if dish["id"] not in existing:
                db.add(Dish(id=dish["id"], restaurant_id=dish["restaurant_id"], data=dish))



if __name__ == "__main__":
    seed()
