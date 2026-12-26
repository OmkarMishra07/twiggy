import json
from pathlib import Path

from sqlalchemy import select

from twiggy.db import Dish, Restaurant, Session

DATA = Path(__file__).resolve().parents[1] / "data"


def seed():
    with Session.begin() as db:
        if db.scalar(select(Restaurant.id).limit(1)):
            return
        for restaurant in json.loads((DATA / "restaurants.json").read_text()):
            db.add(Restaurant(id=restaurant["id"], city=restaurant["city"],
                              data=restaurant))
        db.flush()
        for dish in json.loads((DATA / "dishes.json").read_text()):
            db.add(Dish(id=dish["id"], restaurant_id=dish["restaurant_id"], data=dish))


if __name__ == "__main__":
    seed()
