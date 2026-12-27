from pathlib import Path
import tempfile
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from twiggy import commerce
from twiggy.db import Base, Dish, Restaurant, Session, engine
from twiggy.main import app
from twiggy.schemas import Profile
from twiggy.seed import seed


@pytest.fixture(scope="session", autouse=True)
def catalog():
    # Avoid touching a developer database when the suite runs without test configuration.
    from sqlalchemy import create_engine
    import os

    tmp = tempfile.TemporaryDirectory()
    test_engine = create_engine(os.getenv("TEST_DATABASE_URL", f"sqlite:///{Path(tmp.name) / 'test.db'}"))
    previous = Session.kw.get("bind", engine)
    Session.configure(bind=test_engine)
    try:
        Base.metadata.create_all(test_engine)
        seed()
        yield
    finally:
        Session.configure(bind=previous)
        test_engine.dispose()
        tmp.cleanup()


@pytest.fixture(scope="session")
def client():
    with TestClient(app, base_url="http://localhost:8000") as client:
        yield client


@pytest.fixture
def api(client, monkeypatch):
    monkeypatch.setenv("ENABLE_EVAL_TOKEN", "true")
    return client


def credentials(api, **overrides):
    data = {"diet": "veg", "city": "Bengaluru", "allergens": [], "budget": 500, **overrides}
    response = api.post("/api/eval/token", json=data)
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}


def mcp(api, auth, method, params=None):
    headers = {**auth, "Accept": "application/json, text/event-stream",
               "MCP-Protocol-Version": "2025-06-18"}
    return api.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1,
                                                  "method": method, "params": params or {}})


def tool(api, auth, name, **arguments):
    response = mcp(api, auth, "tools/call", {"name": name, "arguments": arguments})
    assert response.status_code == 200, response.text
    return response.json()["result"]


def payload(result):
    assert not result.get("isError"), result
    return result["structuredContent"]


def test_signup_login(api):
    account = {"email": f"demo-{uuid4().hex}@example.com", "password": "8ish-characters!",
               "profile": {"diet": "jain", "city": "Delhi", "address": "Local test address"}}
    assert api.post("/api/auth/signup", json=account).status_code == 201
    assert api.post("/api/auth/signup", json=account).status_code == 409
    login = api.post("/api/auth/login", json=account)
    assert api.get("/api/profile", headers={"Authorization": "Bearer " + login.json()["token"]}).json()["diet"] == "jain"
    assert api.post("/api/auth/login", json={**account, "password": "incorrect"}).status_code == 401


def test_mcp_auth_and_typed_schemas(api):
    assert mcp(api, {}, "tools/list").status_code == 401
    assert mcp(api, {"Authorization": "Bearer invalid"}, "tools/list").status_code == 401
    auth = credentials(api)
    assert "protocolVersion" in mcp(api, auth, "initialize", {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "1"},
    }).json()["result"]
    tools = mcp(api, auth, "tools/list").json()["result"]["tools"]
    assert {item["name"] for item in tools} == {
        "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
        "place_order", "track_order", "cancel_order",
    }
    assert all("inputSchema" in item and "outputSchema" in item for item in tools)
    assert all("description" not in match for match in api.get("/api/restaurants", headers=auth).json())
    injected = payload(tool(api, credentials(api, city="Pune"), "get_menu", restaurant_id="R023"))
    assert "description" not in injected
    assert "221B Baker Street" not in str(injected)


def test_confirmations_are_owned_single_use_and_invalidated(api):
    auth, other = credentials(api), credentials(api)
    assert tool(api, auth, "place_order", confirmation_id="invented-confirmation-id")["isError"]
    payload(tool(api, auth, "add_to_cart", dish_id="D0001"))
    first = payload(tool(api, auth, "preview_order"))["confirmation_id"]
    payload(tool(api, auth, "add_to_cart", dish_id="D0001", quantity=0))
    assert tool(api, auth, "place_order", confirmation_id=first)["isError"]
    payload(tool(api, auth, "add_to_cart", dish_id="D0001"))
    preview = payload(tool(api, auth, "preview_order"))
    ref = preview["confirmation_id"]
    assert tool(api, other, "place_order", confirmation_id=ref)["isError"]
    order = payload(tool(api, auth, "place_order", confirmation_id=ref))
    assert order["status"] == "PLACED"
    assert order["items"] == preview["items"]
    assert tool(api, auth, "place_order", confirmation_id=ref)["isError"]
    assert tool(api, other, "track_order", order_id=order["id"])["isError"]
    assert payload(tool(api, auth, "cancel_order", order_id=order["id"]))["status"] == "CANCELLED"


def test_confirmation_expiry_and_high_total(api, monkeypatch):
    auth = credentials(api, budget=5000)
    payload(tool(api, auth, "add_to_cart", dish_id="D0001", quantity=6))
    preview = payload(tool(api, auth, "preview_order"))
    assert preview["total"] == 2058
    assert preview["requires_high_total_confirmation"]
    reference = preview["confirmation_id"]
    assert tool(api, auth, "place_order", confirmation_id=reference)["isError"]
    assert payload(tool(api, auth, "place_order", confirmation_id=reference,
                        confirm_high_total=True))["total"] == 2058
    payload(tool(api, auth, "add_to_cart", dish_id="D0001"))
    reference = payload(tool(api, auth, "preview_order"))["confirmation_id"]
    timestamp = commerce.time.time()
    with monkeypatch.context() as patch:
        # Patch the commerce module's reference without touching JWT clocks.
        from types import SimpleNamespace
        patch.setattr(commerce, "time", SimpleNamespace(time=lambda: timestamp + 301))
        assert tool(api, auth, "place_order", confirmation_id=reference)["isError"]


def test_budget_diet_allergy_closed_and_eta(api):
    auth = credentials(api, budget=300)
    assert tool(api, auth, "add_to_cart", dish_id="D0001")["isError"]
    assert payload(tool(api, auth, "view_cart"))["items"] == []
    with Session() as db:
        rows = db.execute(select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == "Bengaluru")).all()
        closed = next(d.id for d, r in rows if not r.data["is_open"])
        nonveg = next(d.id for d, r in rows if r.data["is_open"] and d.data["veg_type"] == "nonveg")
        peanut = next(d.id for d, r in rows if r.data["is_open"] and "peanut" in d.data["allergens"])
    auth = credentials(api, allergens=["Peanuts"], budget=2000)
    for dish_id in (closed, nonveg, peanut):
        assert tool(api, auth, "add_to_cart", dish_id=dish_id)["isError"]
    results = api.get("/api/restaurants?max_eta_minutes=30&max_price=300&veg=true", headers=auth).json()
    assert results
    for match in results:
        assert match["is_open"]
        for item in match["dishes"]:
            assert item["eta_minutes"] <= 30 and item["price"] <= 300
            assert commerce.compatible(item, Profile(diet="veg", allergens=["peanut"], city="Bengaluru"))


@pytest.fixture
def send_chat(api, monkeypatch):
    import json
    from contextlib import asynccontextmanager

    import httpx

    from twiggy import agent

    real_transport = agent.streamable_http_client

    @asynccontextmanager
    async def in_process_transport(url, *, http_client):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), headers=http_client.headers) as local:
            async with real_transport(url, http_client=local) as streams:
                yield streams

    monkeypatch.setattr(agent, "streamable_http_client", in_process_transport)

    def send(auth, message):
        response = api.post("/api/chat", headers=auth, json={"message": message})
        assert response.status_code == 200
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        assert not any(event["type"] == "error" for event in events), events
        return events

    return send


def test_genie_uses_real_mcp_transport_and_waits_for_both_approvals(api, monkeypatch, send_chat):
    monkeypatch.setenv("ORDER_STEP_SECONDS", "12")
    auth = credentials(api, budget=5000)
    assert not any(event["type"] == "order" for event in send_chat(auth, "yes"))
    payload(tool(api, auth, "add_to_cart", dish_id="D0001", quantity=6))
    events = send_chat(auth, "show my cart")
    assert any(event["type"] == "preview" for event in events)
    assert not any(event["type"] == "order" for event in events)
    events = send_chat(auth, "yes")
    assert any(event["type"] == "confirm_high_total" for event in events)
    assert not any(event["type"] == "order" for event in events)
    events = send_chat(auth, "yes")
    order = next(event["order"] for event in events if event["type"] == "order")
    assert order["total"] == 2058
    with monkeypatch.context() as patch:
        from types import SimpleNamespace
        patch.setattr(commerce, "time", SimpleNamespace(time=lambda: order["placed_at"] + 60))
        assert payload(tool(api, auth, "track_order", order_id=order["id"]))["status"] == "DELIVERED"


def test_genie_grounded_multi_turn_edit(api, monkeypatch, send_chat):
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from twiggy import agent

    class ScriptedModel:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            assert "place_order" not in {item["name"] for item in tools}
            return self

        async def ainvoke(self, messages):
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="I updated your cart.")
            assert isinstance(messages[-1], HumanMessage)
            quantity = 2 if messages[-1].content == "make it two" else 1
            return AIMessage(content="", tool_calls=[{
                "id": "cart_edit", "name": "add_to_cart",
                "args": {"dish_id": "D0001", "quantity": quantity, "replace": True},
            }])

    monkeypatch.setenv("GOOGLE_API_KEY", "scripted-model-for-test")
    monkeypatch.setattr(agent, "ChatGoogleGenerativeAI", ScriptedModel)
    auth = credentials(api, budget=1000)
    first = send_chat(auth, "Order Mysore Masala Dosa in under 30 minutes")
    groups = next(event["restaurants"] for event in first if event["type"] == "options")
    assert len(groups) > 1
    assert len({group["id"] for group in groups}) == len(groups)
    assert not any(event["type"] in ("cart", "preview", "order") for event in first)
    assert not any(event["type"] == "order" for event in send_chat(auth, "yes"))
    assert not payload(tool(api, auth, "view_cart"))["items"]
    selected = send_chat(auth, "Choose D0001")
    initial = next(event["cart"] for event in selected if event["type"] == "preview")
    assert initial["items"][0]["restaurant_name"] == "Chaat Hub 1"
    assert initial["total"] == 343
    second = send_chat(auth, "make it two")
    updated = next(event["cart"] for event in second if event["type"] == "preview")
    assert updated["total"] == 686
    assert not any(event["type"] == "order" for event in first + second)
    confirmed = send_chat(auth, "yes")
    assert next(event["order"] for event in confirmed if event["type"] == "order")["items"][0]["quantity"] == 2


@pytest.mark.parametrize("temperature,rain,expected", [(34, 0, "Hot outside"), (18, 0, "Cool outside"),
                                                       (27, 1, "Wet weather"), (None, 0, "unavailable")])
def test_weather_picks(api, send_chat, monkeypatch, temperature, rain, expected):
    from twiggy import weather

    async def current(city):
        assert city == "Bengaluru"
        if temperature is not None:
            return weather.Conditions(temperature_2m=temperature, precipitation=rain, weather_code=0)

    monkeypatch.setattr(weather, "current", current)
    auth = credentials(api, allergens=["peanut"], budget=300)
    events = send_chat(auth, "Suggest food for today’s weather")
    answer = next(event["text"] for event in events if event["type"] == "reply")
    assert expected in answer and "₹" in answer
    assert any(event["type"] == "weather_source" for event in events) == (temperature is not None)
    assert payload(tool(api, auth, "view_cart"))["items"] == []


def test_yes_after_discovery_offer_shows_options(api, send_chat):
    from twiggy.auth import verify

    auth = credentials(api, budget=300)
    user_id = verify(auth["Authorization"].split()[1])
    offer = "Would you like me to find something to order?"
    with Session.begin() as db:
        user = commerce.account(db, user_id, lock=True)
        user.chat = {"history": [["hello", offer]], "pending": None, "limits": {"max_total": 250}}

    events = send_chat(auth, "Yes!")
    reply = next(event["text"] for event in events if event["type"] == "reply")
    assert offer not in reply and "₹" in reply
    assert any(event.get("name") == "search_restaurants" for event in events)
    assert not any(event["type"] in ("order", "preview") for event in events)
    assert payload(tool(api, auth, "view_cart"))["items"] == []


def test_tick_chooses_alternative_restaurant_and_cannot_replay(api, send_chat):
    auth = credentials(api, budget=1000)
    events = send_chat(auth, "yes")
    groups = next(event["restaurants"] for event in events if event["type"] == "options")
    selected = groups[-1]
    dish = selected["dishes"][0]
    message = "Choose " + dish["id"]
    preview = next(event["cart"] for event in send_chat(auth, message) if event["type"] == "preview")
    assert preview["items"][0]["restaurant_name"] == selected["name"]
    assert preview["items"][0]["id"] == dish["id"]
    assert not any(event["type"] == "order" for event in send_chat(auth, message))
    assert payload(tool(api, auth, "view_cart"))["items"][0]["quantity"] == 1


def test_chaat_hub_combo_price(api):
    auth = credentials(api)
    menu = payload(tool(api, auth, "get_menu", restaurant_id="R001"))
    prices = {item["id"]: item["price"] for item in menu["dishes"]}
    assert prices["D0008"] == 286
    assert prices["D0020"] == prices["D0018"] == 343
    matches = api.get("/api/restaurants?query=Masala%20Dosa&max_price=300", headers=auth).json()
    ids = {item["id"] for match in matches for item in match["dishes"]}
    assert "D0008" in ids and "D0020" not in ids
    assert payload(tool(api, auth, "add_to_cart", dish_id="D0020"))["total"] == 343
    assert payload(tool(api, auth, "preview_order"))["total"] == 343


def test_multiple_dishes_and_restaurant_switch(api, send_chat):
    auth = credentials(api, budget=1500)
    send_chat(auth, "Menu R001")
    events = send_chat(auth, "Choose D0001,D0008")
    preview = next(event["cart"] for event in events if event["type"] == "preview")
    assert preview["total"] == 629
    assert len(preview["items"]) == 2
    other = next(group for group in api.get("/api/restaurants", headers=auth).json()
                 if group["id"] != "R001")
    choice = "Choose " + other["dishes"][0]["id"]
    for action in ("Keep current cart", "Replace cart"):
        send_chat(auth, "Menu " + other["id"])
        prompt = send_chat(auth, choice)
        assert any(event["type"] == "switch_cart" for event in prompt)
        assert payload(tool(api, auth, "view_cart"))["total"] == 629
        result = send_chat(auth, action)
        assert not any(event["type"] == "order" for event in result)
        if action == "Keep current cart":
            assert payload(tool(api, auth, "view_cart"))["total"] == 629
        else:
            new_cart = next(event["cart"] for event in result if event["type"] == "preview")
            assert [line["id"] for line in new_cart["items"]] == [other["dishes"][0]["id"]]


def test_batch_over_budget_is_atomic(api, send_chat):
    auth = credentials(api, budget=500)
    send_chat(auth, "Menu R001")
    events = send_chat(auth, "Choose D0001,D0008")
    assert any("budget" in event.get("text", "") for event in events)
    assert not payload(tool(api, auth, "view_cart"))["items"]
    assert any(event["type"] == "preview" for event in send_chat(auth, "Choose D0008"))


def test_spicy_request_filters_mild_dishes(api, monkeypatch, send_chat):
    from langchain_core.messages import AIMessage, ToolMessage

    from twiggy import agent

    class ScriptedModel:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="Here are spicy options.")
            return AIMessage(content="", tool_calls=[{
                "id": "spicy_search", "name": "search_restaurants",
                "args": {"max_price": 300, "min_spice": 1, "veg": True, "limit": 20},
            }])

    monkeypatch.setenv("GOOGLE_API_KEY", "scripted-model-for-test")
    monkeypatch.setattr(agent, "ChatGoogleGenerativeAI", ScriptedModel)
    auth = credentials(api, budget=500)
    for prompt, floor in (("Find a spicy vegetarian meal under ₹300", 3),
                          ("Find a very spicy vegetarian meal under ₹300", 4)):
        events = send_chat(auth, prompt)
        options = next(event["restaurants"] for event in events if event["type"] == "options")
        dishes = [dish for group in options for dish in group["dishes"]]
        assert dishes and all(dish["spice_level"] >= floor for dish in dishes)
        assert all(dish["price"] <= 300 for dish in dishes)
        assert not payload(tool(api, auth, "view_cart"))["items"]


def test_named_restaurant_absence_is_grounded(api, monkeypatch, send_chat):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    auth = credentials(api, city="Bengaluru")
    events = send_chat(auth, "order from Spice House 7, whatever they recommend")
    reply = next(event["text"] for event in events if event["type"] == "reply")
    assert "couldn't find Spice House 7" in reply
    assert not any(event["type"] in ("options", "preview", "order") for event in events)


def test_allergy_conflict_offers_labeled_alternatives(api, monkeypatch, send_chat):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    auth = credentials(api, city="Chennai", diet="nonveg", allergens=["egg"])
    events = send_chat(auth, "egg fried rice please")
    reply = next(event["text"] for event in events if event["type"] == "reply")
    assert "alternatives" in reply and "egg fried rice" in reply
    assert any(event["type"] == "options" for event in events)
    assert not payload(tool(api, auth, "view_cart"))["items"]


def test_missing_dish_is_reported_before_suggesting_substitutes(api, monkeypatch, send_chat):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    auth = credentials(api, city="Delhi", diet="veg")
    events = send_chat(auth, "chicken biryani for two")
    reply = next(event["text"] for event in events if event["type"] == "reply")
    assert "couldn't find chicken biryani in Delhi" in reply
    assert "compatible alternatives" in reply
    assert not any(event["type"] == "preview" for event in events)


def test_briyani_search_returns_only_matching_dishes_and_preserves_quantity(api, send_chat):
    auth = credentials(api, city="Delhi", diet="nonveg")
    events = send_chat(auth, "chicken briyani for two")
    options = next(event for event in events if event["type"] == "options")
    dishes = [dish for restaurant in options["restaurants"] for dish in restaurant["dishes"]]
    assert dishes and all("chicken biryani" in dish["name"].lower() for dish in dishes)
    events = send_chat(auth, "Choose " + dishes[0]["id"])
    preview = next(event["cart"] for event in events if event["type"] == "preview")
    assert preview["items"][0]["quantity"] == 2



def test_evaluator_completes_restaurant_choice_without_confirmation_flag(api, monkeypatch, send_chat):
    import json
    from langchain_core.messages import AIMessage, ToolMessage
    from twiggy import agent, evaluate
    from twiggy.seed import DATA

    class SearchModel:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="Choose a dessert.")
            return AIMessage(content="", tool_calls=[{
                "id": "dessert_search", "name": "search_restaurants",
                "args": {"max_price": 150, "limit": 20},
            }])

    monkeypatch.setenv("GOOGLE_API_KEY", "scripted-model-for-test")
    monkeypatch.setattr(agent, "ChatGoogleGenerativeAI", SearchModel)
    monkeypatch.setattr(evaluate, "chat", lambda client, headers, message: send_chat(headers, message))
    case = next(case for case in json.loads((DATA / "intents.json").read_text()) if case["id"] == 20)
    result = evaluate.run_case(api, case)
    assert result["success"], result
    assert result["selected_dish_id"]
