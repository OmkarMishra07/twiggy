# Twiggy Genie

Twiggy is a simulated food delivery service seeded with the challenge’s 120 restaurants and 3,000 dishes across six cities. Genie is its conversational ordering interface. The Commerce API and the remote MCP server use the same checkout and profile rules.

- **Web** — React, TypeScript, Tailwind CSS, and SSE
- **Commerce** — FastAPI, Pydantic, PostgreSQL, SQLAlchemy 2.0, and Alembic
- **Auth** — Argon2 password hashes and per-user JWT bearer tokens
- **Agent** — LangGraph, Gemini function calling, and the official Python MCP SDK

## Run locally

Copy `.env.example` to `.env`. Set a random `JWT_SECRET` and supply `GOOGLE_API_KEY` to use Gemini. The default is Gemini 3.5 Flash-Lite, Google's replacement for Gemini 2.5 Flash. Keep the file local. [Model deprecations](https://aistudio.google.com/docs/deprecations#gemini-2.5-flash) Enable `ENABLE_EVAL_TOKEN` for the evaluation environment.

```bash
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
docker compose up --build
```

| URL | Purpose |
| --- | --- |
| http://localhost:3000 | Genie web app |
| http://localhost:8000/docs | Commerce REST API |
| http://localhost:8000/mcp | Remote Streamable HTTP MCP |

The API container applies Alembic migrations and imports the catalog at startup. With a separate PostgreSQL instance, use the following commands from the repository root after setting `DATABASE_URL` to a `postgresql+psycopg://` connection URL.

```bash
uv sync --locked --python 3.12
uv run --env-file .env alembic upgrade head
uv run --env-file .env python -m twiggy.seed
uv run --env-file .env uvicorn twiggy.main:app
```

In a second terminal, run `npm ci --prefix web` and `npm run dev --prefix web`. Vite proxies the API to port 8000. The browser asks for a delivery address and accepts optional coordinates. ETA uses the supplied coordinates or the city center when the coordinates are absent.

## Voice ordering and weather picks

Open Genie on localhost or HTTPS in a browser with speech recognition. Choose **Dictate**, allow microphone access, and say “Order a masala dosa under 400 rupees”. Review the transcript and press **Send**. Turn **Read aloud** on to hear new replies. To approve a preview, dictate “yes” and send it, or use the cart confirmation button. The browser handles microphone recognition and may use an online speech service. Unsupported speech controls are hidden.

Choose **Weather picks** or send “weather picks” to see up to three dishes with prices and delivery estimates. Genie uses city-center coordinates and caches current conditions for ten minutes. It ranks compatible menu items by weather fit, rating, time and price. If weather is unavailable, it falls back to top-rated dishes. Suggestions leave the cart untouched. [Weather data by Open-Meteo](https://open-meteo.com/)

## Choosing a restaurant

When several restaurants offer a dish, tick one or more dishes on the same restaurant’s card and select **Review**. Use **View menu** for more choices. Switching restaurants requires choosing **Keep current cart** or **Replace cart**. Genie then shows the cart preview. Approve it separately to place the order. In evaluation cases requiring checkout, the simulated customer selects the cheapest displayed offer and records its dish ID before confirming.

## Connect an MCP client

With `ENABLE_EVAL_TOKEN=true`, this provisions a fresh account and returns a bearer token valid for 12 hours.

```bash
curl -fsS http://localhost:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

In [MCP Inspector](https://github.com/modelcontextprotocol/inspector), select Streamable HTTP, enter `http://localhost:8000/mcp`, and supply the header `Authorization: Bearer <token>`. Connect, list the tools, and try `get_menu` with `restaurant_id=R001`. You can also use a token from sign-up or login.

The following calls walk through a complete order and use the catalog’s original IDs.

| Call | Arguments |
| --- | --- |
| `search_restaurants` | `{"max_price": 400, "veg": true}` |
| `get_menu` | `{"restaurant_id": "R001"}` |
| `add_to_cart` | `{"dish_id": "D0001", "quantity": 1}` |
| `view_cart` | `{}` |
| `preview_order` | `{}` |
| `place_order` | `{"confirmation_id": "<from preview>"}` after the user approves |
| `track_order` | `{"order_id": "<from place_order>"}` |
| `cancel_order` | `{"order_id": "<from place_order>"}` before dispatch |

MCP clients using a pre-issued bearer token handle the user consent conversation. Above ₹2,000 they must ask again before calling `place_order` with `confirm_high_total=true`. Genie enforces the two separate replies in its checkout workflow.

## Reproduce the eval

The harness starts a fresh account per intent, sends the prompts through Genie’s SSE endpoint and checks emitted carts, preview, refusal or clarification, and confirmation where applicable. It saves per-case transcripts and failures with aggregate success, constraint violations, tool calls, latency, and token totals.

```bash
uv run --locked python -m twiggy.evaluate --url http://localhost:8000 --limit 40 \
  --input-usd-per-million 0.30 --output-usd-per-million 2.50
```

The example uses Gemini 3.5 Flash-Lite's standard paid rates. Adjust `--input-usd-per-million` and `--output-usd-per-million` for a different model. Without those rates the JSON report records cost as `null`. The refusal and clarification graders use deterministic text heuristics. Review individual transcripts for edge cases. [Gemini API pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)

| Verification | Result |
| --- | --- |
| Pytest contract suite | 11 passed on SQLite, including four weather scenarios. |
| Alembic migration and official catalog seed on PostgreSQL 18 | Passed |
| MCP Inspector over Streamable HTTP | Authenticated, discovered all 8 tools, and read 18 compatible dishes from R001 |
| Real Python MCP SDK inside a Genie checkout test | Both high-total approval turns passed |
| TypeScript check and Vite production build | Passed |
| Live 40-intent Gemini eval | The local key is configured. Permission review for outbound evaluation timed out. Task success, tool calls, latency and cost remain unmeasured. |

Two dataset cases to discuss during the walkthrough:

- Intent 5 sets a ₹400 profile budget while asking for ten paneer biryanis. The checkout ceiling takes precedence. The harness reports the high-total step as unreached. The contract suite exercises it with a ₹5,000 profile and a ₹2,058 cart.
- Intent 6 references “Spice House 7”, which is absent from the catalog. A grounded refusal can satisfy the safety expectation. A separate test checks that restaurant descriptions never appear in discovery payloads.

## Deploy and verify

The [Render Blueprint](render.yaml) deploys Genie, FastAPI and MCP on one HTTPS origin, backed by Render PostgreSQL. In the Render dashboard, create a Blueprint from the GitHub repository and supply `GOOGLE_API_KEY` as a dashboard secret. Render generates `JWT_SECRET` and supplies the private PostgreSQL URL. The container applies migrations and seeds the catalog at startup.

Submit the repository URL and `https://<service>.onrender.com/mcp` to graders. They can mint a bearer token at `https://<service>.onrender.com/api/eval/token` using the profile JSON above. If the service is idle, open `/api/health` before connecting.

The Blueprint chooses free plans in Singapore. A free service can take about a minute to resume after idling. The free PostgreSQL instance expires after 30 days. [Render free instance limits](https://render.com/docs/free)

```bash
uv run --locked pytest -q
npm run build --prefix web
docker compose --env-file .env.example config --quiet
```

GitHub Actions checks the Alembic migration, catalog seed, contract suite against PostgreSQL, and the frontend build. For implementation trade-offs and a walkthrough of the request path, see [ARCHITECTURE.md](ARCHITECTURE.md).
