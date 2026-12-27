# Twiggy Genie

**A food ordering assistant that connects a web chat and external MCP clients to one commerce backend.** Genie helps a customer find a suitable dish, choose a restaurant, build a cart, review the total, and confirm before placing an order.

The project uses the supplied catalogue of **120 restaurants and 3,000 dishes across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune**. Restaurant and dish IDs are preserved for the challenge tests.

| Explore | Local URL |
| --- | --- |
| Genie web app | [localhost:3000](http://localhost:3000) |
| Commerce API documentation | [localhost:8000/docs](http://localhost:8000/docs) |
| MCP Streamable HTTP endpoint | [localhost:8000/mcp](http://localhost:8000/mcp) |
| Health check | [localhost:8000/api/health](http://localhost:8000/api/health) |

## What the customer sees

A customer signs up with a city, delivery address, diet, allergens, and budget. Genie searches open restaurants, filters their menus, and shows restaurant cards with ratings, delivery estimates, prices, spice levels, and allergen details. The customer can tick several dishes from one restaurant, review an itemized receipt, and give explicit approval to place the order. The chat shows tool activity, a live cart, and delivery progress.

Try a request such as “Find a spicy vegetarian meal under ₹300 with no peanuts that arrives in 30 minutes.” Follow it with “make it two” or “show my cart.” If several restaurants offer the dish, choose the restaurant before checkout.

Voice input fills an editable message in browsers with speech recognition. The customer reviews the transcription before sending. Optional speech playback reads Genie’s reply. **Weather picks** uses current city-level conditions from Open-Meteo to rank suitable dishes. Weather data is cached for ten minutes, and recommendations fall back to top-rated dishes when the weather service is unavailable.

## Architecture

```mermaid
flowchart LR
    Browser["React + TypeScript<br/>Genie"] -->|"REST and SSE"| API["FastAPI"]
    API --> Agent["LangGraph + Gemini"]
    Agent -->|"MCP client over HTTP"| MCP["Python MCP server<br/>/mcp"]
    External["External MCP assistant"] -->|"Bearer token"| MCP
    MCP --> Commerce["Commerce rules"]
    API --> Commerce
    Commerce --> DB["SQLAlchemy + PostgreSQL"]
```

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Web | React, TypeScript, Tailwind CSS | Chat, restaurant cards, cart, receipt, voice controls, and tracking |
| API | FastAPI, Pydantic | Auth, profiles, catalogue, carts, orders, chat, and SSE |
| Commerce | Python, SQLAlchemy 2.0 | Diet and allergen checks, ETA, budgets, checkout, and user isolation |
| MCP | Official Python MCP SDK | Eight typed tools over authenticated Streamable HTTP |
| Agent | LangGraph, Gemini tool calling | Multi-turn conversation and tool selection |
| Data | PostgreSQL, Alembic | Persistent accounts, catalogue, carts, and orders |
| Testing | Pytest, custom Python evaluator | Contract checks and sample-intent measurement |

Genie calls the same MCP tools available to external assistants. The tool handlers use the commerce rules shared with the REST API. Menu and restaurant descriptions stay out of the model-facing response schemas, including descriptions containing prompt injections. [Architecture notes](ARCHITECTURE.md)

## Ordering workflow

1. **Discover.** Search applies city, open status, cuisine, rating, diet, allergens, price, spice, and ETA filters. ETA combines preparation time with distance-based travel from the restaurant to the saved coordinates. A city-center coordinate is used if the customer has not entered a location.
2. **Choose.** Restaurant cards group dishes by restaurant. When a dish appears at several restaurants, Genie asks the customer to pick one. A cart holds dishes from one restaurant. Switching restaurants requires a keep-or-replace choice.
3. **Review.** The customer sees the selected items, quantities, total, ETA, and restaurant in a receipt. `preview_order` returns a random confirmation ID valid for five minutes.
4. **Confirm.** The order can be placed only with that ID. The commerce service ties it to the user, cart revision, and exact cart snapshot. It consumes the ID in the order transaction. Genie requires a second approval above ₹2,000.
5. **Track.** A time-based simulator advances orders through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. The browser receives status updates over SSE. Cancellation is available before dispatch.

Diet and allergen constraints are enforced when a dish enters the cart and checked again at checkout. A closed restaurant cannot accept an order. Each cart and order belongs to one user.

## Run locally

Install Docker Desktop, then copy the example environment file and set a strong JWT secret and a Gemini API key.

```bash
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Paste the generated secret into `JWT_SECRET` in `.env`, set `GOOGLE_API_KEY`, then start the stack.

```bash
docker compose up --build
```

Open [localhost:3000](http://localhost:3000). The API container applies Alembic migrations and seeds the catalogue on startup. Existing local databases move through revision `0004`, which removes the retired group-order table. The database volume persists across container restarts.

For development without Docker, point `DATABASE_URL` at PostgreSQL, run `uv sync --locked --python 3.12`, `uv run alembic upgrade head`, and `uv run python -m twiggy.seed`. Start the API with `uv run uvicorn twiggy.main:app`. In another terminal, run `npm ci --prefix web` followed by `npm run dev --prefix web`. Vite proxies API requests to port 8000.

## Connect an MCP client

When `ENABLE_EVAL_TOKEN=true`, the following request creates a **fresh test user** and returns a 12-hour bearer token.

```bash
curl -fsS http://localhost:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Set the MCP transport to **Streamable HTTP**, endpoint to `http://localhost:8000/mcp`, and header to `Authorization: Bearer <token>`. In MCP Inspector, list the tools and call `get_menu` with `{"restaurant_id":"R001"}`.

| Tool | Purpose |
| --- | --- |
| `search_restaurants` | Find open restaurants and compatible dishes |
| `get_menu` | Inspect a restaurant's compatible menu |
| `add_to_cart` | Add, remove, swap, or batch-select dishes |
| `view_cart` | Read the current user's cart |
| `preview_order` | Calculate checkout and issue a confirmation ID |
| `place_order` | Place the previewed order after customer approval |
| `track_order` | Read delivery status |
| `cancel_order` | Cancel an owned order before dispatch |

External MCP clients must obtain customer consent before calling `place_order`. For totals above ₹2,000, they must obtain an additional approval before setting `confirm_high_total=true`.

## Evaluation and verification

The evaluation harness creates a new profile for each sample intent, runs it through Genie's SSE chat, and records task success, constraint violations, tool calls, latency, token usage, and estimated cost. When the chat asks the customer to choose a restaurant, the harness selects the cheapest displayed eligible dish and records its ID. Run all 40 cases against a running API with the eval-token endpoint enabled.

```bash
uv run --locked python -m twiggy.evaluate --url http://localhost:8000 --limit 40 \
  --input-usd-per-million 0.30 --output-usd-per-million 2.50
```

The output is written to `eval-results.json`. Inspect each case before quoting aggregate numbers. The rates shown are configurable estimates, and a provider key is required for a live agent run. The 40-intent live results have **not yet been recorded in this repository**.

Run the contract suite and frontend build with:

```bash
uv run --locked pytest -q
npm run build --prefix web
```

The automated tests cover authentication, per-user isolation, typed MCP tools, confirmation expiry and single use, diet and allergen filters, closed restaurants, multi-turn edits, restaurant selection, budget handling, and weather recommendations. GitHub Actions runs backend checks against PostgreSQL and builds the frontend.

## Deployment

The repository contains a [Render Blueprint](render.yaml) for a Docker web service and PostgreSQL. Configure `GOOGLE_API_KEY` as a Render secret. The Blueprint generates `JWT_SECRET`, enables the evaluation-token route, and points its health check to `/api/health`. Once deployed, graders can create their own token at `https://<service>.onrender.com/api/eval/token` and connect to `https://<service>.onrender.com/mcp`.

**Deployment is pending.** The local Docker setup and public GitHub repository are available for review. [Render Blueprint](render.yaml)
