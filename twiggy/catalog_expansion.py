"""Synthetic demo dishes shared across restaurant menus."""

# Name, diet, Jain suitability, allergens, price, prep minutes, spice.
DISHES = (
    ("Chicken Biryani", "nonveg", False, ["dairy"], 229, 22, 4),
    ("Veg Dum Biryani", "veg", False, ["dairy"], 179, 19, 3),
    ("Paneer Biryani", "veg", False, ["dairy"], 199, 21, 3),
    ("Masala Dosa", "veg", False, [], 129, 16, 3),
    ("Idli Sambar", "veg", False, [], 99, 12, 2),
    ("Chole Bhature", "veg", False, ["gluten"], 159, 18, 3),
    ("Dal Tadka", "veg", False, ["dairy"], 149, 16, 2),
    ("Jain Jeera Rice", "veg", True, [], 119, 12, 1),
    ("Veg Hakka Noodles", "veg", False, ["gluten", "soy"], 169, 17, 3),
    ("Egg Fried Rice", "egg", False, ["egg", "soy", "gluten"], 179, 16, 2),
    ("Margherita Pizza", "veg", False, ["dairy", "gluten"], 209, 21, 1),
    ("Veg Burger", "veg", False, ["gluten", "soy"], 139, 15, 2),
    ("Grilled Chicken Wrap", "nonveg", False, ["gluten", "dairy"], 189, 18, 3),
    ("Chocolate Brownie", "veg", False, ["gluten", "dairy"], 109, 9, 1),
    ("Mango Lassi", "veg", False, ["dairy"], 89, 6, 1),
)


def expanded_dishes(restaurants):
    for restaurant_id in restaurants:
        offset = int(restaurant_id[1:]) - 1
        for index, (name, diet, jain, allergens, price, prep, spice) in enumerate(DISHES):
            yield {
                "id": f"D{3001 + offset * len(DISHES) + index:04d}",
                "restaurant_id": restaurant_id,
                "name": name,
                "veg_type": diet,
                "jain_friendly": jain,
                "allergens": allergens,
                "price": price + (offset % 5) * 4,
                "prep_minutes": prep + offset % 4,
                "spice_level": spice,
                "rating": round(3.8 + (offset % 8) / 10, 1),
            }
