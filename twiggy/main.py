import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import jwt
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from twiggy import commerce
from twiggy.agent import stream_turn
from twiggy.auth import dummy_hash, hasher, issue, verify
from twiggy.db import Session, User
from twiggy.mcp_server import server
from twiggy.schemas import Cart, Credentials, Match, OrderView, Preview, Profile, Signup

mcp_app = server.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with server.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce", lifespan=lifespan)
bearer = HTTPBearer(auto_error=False)
logger = logging.getLogger(__name__)


def identity(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if credentials:
        try:
            return verify(credentials.credentials), credentials.credentials
        except jwt.InvalidTokenError:
            pass
    raise HTTPException(401, "Invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"})


Identity = Annotated[tuple[str, str], Depends(identity)]


@app.exception_handler(commerce.CommerceError)
async def commerce_error(request, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/auth/signup", status_code=201)
def signup(payload: Signup):
    password = hasher.hash(payload.password)
    try:
        with Session.begin() as db:
            user = User(email=payload.email.lower(), password=password, profile=payload.profile.model_dump())
            db.add(user)
            db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "An account with that email already exists") from exc
    return {"token": issue(user.id)}


@app.post("/api/auth/login")
def login(payload: Credentials):
    with Session() as db:
        user = db.scalar(select(User).where(User.email == payload.email.lower()))
        try:
            hasher.verify(user.password if user and user.password else dummy_hash, payload.password)
        except VerificationError:
            raise HTTPException(401, "Invalid email or password") from None
        if user is None:
            raise HTTPException(401, "Invalid email or password")
        return {"token": issue(user.id)}


@app.post("/api/eval/token")
def eval_token(profile: Profile):
    if os.getenv("ENABLE_EVAL_TOKEN", "false").lower() != "true":
        raise HTTPException(404)
    with Session.begin() as db:
        user = User(profile=profile.model_dump())
        db.add(user)
        db.flush()
    return {"token": issue(user.id)}


@app.get("/api/profile")
def read_profile(auth: Identity) -> Profile:
    with Session() as db:
        return Profile(**commerce.account(db, auth[0]).profile)


@app.put("/api/profile")
def update_profile(profile: Profile, auth: Identity) -> Profile:
    with Session.begin() as db:
        user = commerce.account(db, auth[0], lock=True)
        user.profile = profile.model_dump()
        try:
            cart = commerce.cart_snapshot(db, user, user.cart)
            if cart.total > profile.budget:
                user.cart = {}
        except commerce.CommerceError:
            user.cart = {}
        user.checkout = None
        user.revision += 1
        user.chat = {}
    return profile


@app.get("/api/restaurants")
def search(auth: Identity, query: str = "", cuisine: str = "",
           max_price: Annotated[int | None, Query(ge=1)] = None,
           min_rating: Annotated[float, Query(ge=0, le=5)] = 0,
           max_eta_minutes: Annotated[int | None, Query(ge=1)] = None,
           veg: bool | None = None) -> list[Match]:
    return commerce.search(auth[0], query=query, cuisine=cuisine, max_price=max_price,
                           min_rating=min_rating, max_eta_minutes=max_eta_minutes, veg=veg)


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, auth: Identity) -> Match:
    return commerce.menu(auth[0], restaurant_id)


class CartEdit(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=0, le=50)
    replace: bool = False
    remove_dish_id: str | None = None
    max_total: int | None = Field(default=None, ge=1)


@app.get("/api/cart")
def cart(auth: Identity) -> Cart:
    return commerce.view_cart(auth[0])


@app.post("/api/cart")
def edit_cart(payload: CartEdit, auth: Identity) -> Cart:
    return commerce.edit_cart(auth[0], **payload.model_dump())


@app.post("/api/orders/preview")
def preview(auth: Identity) -> Preview:
    return commerce.preview(auth[0])


class Confirmation(BaseModel):
    confirmation_id: str = Field(min_length=20, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    confirm_high_total: bool = False


@app.post("/api/orders", status_code=201)
def place(payload: Confirmation, auth: Identity) -> OrderView:
    return commerce.place(auth[0], **payload.model_dump())


@app.get("/api/orders/{order_id}")
def track(order_id: str, auth: Identity) -> OrderView:
    return commerce.order_action(auth[0], order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, auth: Identity) -> OrderView:
    return commerce.order_action(auth[0], order_id, cancel=True)


def sse(event):
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.get("/api/orders/{order_id}/stream")
async def track_stream(order_id: str, auth: Identity, request: Request):
    first = await asyncio.to_thread(commerce.order_action, auth[0], order_id)

    async def events():
        previous = None
        current = first
        while not await request.is_disconnected():
            if current.status != previous:
                yield sse({"type": "order", "order": current.model_dump(mode="json")})
            if current.status in ("DELIVERED", "CANCELLED"):
                break
            previous = current.status
            await asyncio.sleep(2)
            current = await asyncio.to_thread(commerce.order_action, auth[0], order_id)

    return StreamingResponse(events(), media_type="text/event-stream")


class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=3000)


@app.post("/api/chat")
async def chat(payload: ChatInput, auth: Identity):
    async def events():
        yield sse({"type": "ready"})
        try:
            async with asyncio.timeout(90):
                async for event in stream_turn(*auth, payload.message.strip()):
                    yield sse(event)
        except commerce.CommerceError as exc:
            yield sse({"type": "error", "text": str(exc)})
        except Exception:
            logger.exception("Chat workflow failed")
            yield sse({"type": "error", "text": "Genie could not complete this request. Please try again."})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


frontend = Path(__file__).resolve().parents[1] / "web" / "dist"
if (frontend / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="genie-assets")

    @app.get("/", include_in_schema=False)
    def genie_web():
        return FileResponse(frontend / "index.html")


app.mount("/", mcp_app)
