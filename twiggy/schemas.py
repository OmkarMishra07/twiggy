from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

CITIES = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.076, 72.8777),
    "Delhi": (28.6139, 77.209), "Hyderabad": (17.385, 78.4867),
    "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


def allergen(value: str) -> str:
    key = value.strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {"groundnut": "peanut", "groundnuts": "peanut", "milk": "dairy",
               "wheat": "gluten", "shrimp": "shellfish", "prawns": "shellfish",
               "nuts": "tree_nut", "peanuts": "peanut", "eggs": "egg",
               "tree_nuts": "tree_nut", "soybean": "soy"}
    return aliases.get(key, key)


class Profile(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str
    budget: int = Field(default=500, ge=1, le=100_000)
    address: str = Field(default="", max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("city")
    @classmethod
    def known_city(cls, value):
        for city in CITIES:
            if city.lower() == value.strip().lower():
                return city
        raise ValueError("Choose one of " + ", ".join(CITIES))

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, values):
        return sorted({allergen(value) for value in values if value.strip()})

    @model_validator(mode="after")
    def complete_coordinates(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Provide both coordinates or neither")
        return self


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=8, max_length=128)


class Signup(Credentials):
    profile: Profile


class DishView(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class RestaurantView(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    price_band: int


class Match(RestaurantView):
    dishes: list[DishView]


class Line(DishView):
    restaurant_name: str = ""
    quantity: int


class Cart(BaseModel):
    items: list[Line]
    total: int
    eta_minutes: int
    budget: int


class Preview(Cart):
    confirmation_id: str
    expires_in_seconds: int
    requires_high_total_confirmation: bool


class OrderView(Cart):
    id: str
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    placed_at: float
    address: str
