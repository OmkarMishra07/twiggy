# Twiggy architecture

```mermaid
flowchart LR
    Web["React · Genie"] -->|"REST + SSE"| API["FastAPI"]
    API --> Graph["LangGraph"]
    Graph -->|"Allowed tool schemas"| Gemini
    Graph -->|"Official MCP client"| MCP["/mcp · Streamable HTTP"]
    Host["External MCP client"] -->|"Bearer token"| MCP
    MCP --> Commerce["Commerce service"]
    API --> Commerce
    Commerce --> DB["SQLAlchemy · PostgreSQL"]
```

## The request path

Read [main.py](twiggy/main.py), [mcp_server.py](twiggy/mcp_server.py), [commerce.py](twiggy/commerce.py), then [agent.py](twiggy/agent.py). FastAPI routes cover account, profile, cart, and order operations. FastMCP exposes eight typed contracts through the same database-backed commerce module. Genie uses an MCP client to call those contracts over HTTP, so its requests go through bearer verification and commerce validation just like external callers.

Pydantic validates boundaries and builds the recursive JSON schemas FastMCP advertises. SQLAlchemy creates and manages transactions. Alembic owns the schema history. Dataset restaurant and dish IDs stay stable. Restaurant descriptions stay in the imported catalog for fidelity and are excluded from the response schemas before Gemini sees the data.

## Data model

```mermaid
erDiagram
    USER ||--o{ ORDER : places
    RESTAURANT ||--o{ DISH : offers
    USER {
        string id PK
        string email UK
        string password
        json profile
        json cart
        int revision
        json checkout
        json chat
    }
    RESTAURANT {
        string id PK
        string city
        json data
    }
    DISH {
        string id PK
        string restaurant_id FK
        json data
    }
    ORDER {
        string id PK
        string user_id FK
        json data
    }
```

The `password` column stores an Argon2 hash. The profile holds address, city, diet, allergens, budget, and optional coordinates. The user's cart maps dish IDs to quantities. `checkout` stores the confirmation ID, cart revision, expiry, and itemized snapshot. Orders hold the checkout snapshot and placement timestamp. Restaurant and dish records preserve supplied dataset IDs and fields. Cart dish references are validated in commerce code; the cart is not a separate relational table.

## Checkout and isolation

Each bearer token identifies one account. Cart state lives on that account. Order queries include the account ID in their predicate. Authenticated routes derive user identity from the signed token. Argon2 handles password hashing and PyJWT verifies expiry, issuer and audience.

Preview stores a random confirmation ID, account cart revision, expiry and complete price-and-item snapshot. Placement locks the account row and compares that snapshot against a recalculated cart. The same transaction creates the order, consumes the ID and clears the cart. A concurrent placement request observes the consumed ID after the row lock releases. This is where you enforce the checkout invariant because every client eventually calls the commerce service. Genie’s conversation handles actual user consent. The MCP protocol cannot independently verify what a separate client’s user said.

Genie never binds `place_order` or `cancel_order` to Gemini. Its LangGraph entry edge routes an explicit approval to the confirmation node, which reads the pending reference from stored chat state. Above ₹2,000 the first approval asks again and the second can submit the same preview. A stale preview requires a fresh customer review. A dedicated confirmation path also allows deterministic tests to exercise the safety-critical workflow without buying model calls.

## How Genie asks versus acts

The workflow handles common vague requests and empty-cart references explicitly. Gemini handles natural-language requests that benefit from context and proposes discovery and cart tools with validated arguments. The graph carries recent conversation turns, budget and ETA caps derived from clear text, and the customer’s latest order items. Cart changes carry applicable caps and explicitly recognized allergen exclusions into commerce transactions. Model-chosen alternatives should respect the user’s request and use catalog data.

The browse path performs a city and open-status filter, checks dish compatibility and computes ETA from preparation time and Haversine distance at an assumed 25 km/h, with a four-minute travel minimum. The address is stored for delivery and explicit coordinates determine ETA when provided. The app uses each city center as a coordinate fallback. A cart contains dishes from a single restaurant, and substitutions can remove and add items atomically.

## Streaming and simulation

Chat emits SSE frames for tool start, completion or failure, cart state, previews, and the final reply. The browser reads the stream using fetch so it can send its authorization header. Order tracking uses a separate authenticated SSE endpoint and shows each status as it advances. Simulator state is derived deterministically from timestamps, so it survives server restarts without a background queue. Cancellation records a terminal status before the simulator reaches dispatch.

## Trade-offs and limits

| Choice | Reason and consequence |
| --- | --- |
| JSON catalogue fields and cart on the user row | Preserves the supplied dataset and makes cart revision and checkout updates atomic. Relational columns and indexes would be better for a much larger catalogue. |
| One restaurant per cart | Keeps a single checkout and delivery estimate coherent. Customers choose whether to replace an existing cart when switching restaurants. |
| Rule checks in commerce code | REST, MCP, and Genie share one enforcement point. Gemini cannot bypass diet, allergen, budget, or confirmation checks. |
| Time-based delivery simulator | Demonstrates tracking without a courier service or background worker. It does not represent real dispatch or payment. |
| Browser Web Speech APIs | Provides voice input and playback without storing audio. Availability varies by browser. |
| Weather service with a fallback | Adds city-level recommendations while keeping ordering usable when Open-Meteo is unavailable. |
| Evaluation-token route enabled on the live demo | Lets graders create isolated users without shared credentials. In a production service this route should be disabled or protected separately. |

## Walkthrough checks

1. Try adding the same dish twice under a tight budget. Show the error and the preserved cart. Then explain why validating the running total protects against two individually cheap items.
2. Preview a cart, change its quantity and try placing with the old ID. Explain the revision, the snapshot and the transaction.
3. Ask “make it two” with an empty cart, then with an existing item. Explain how the graph uses cart state and when an ambiguous reference needs a question.
4. Compare the office-order eval with the high-total regression test. The eval’s profile cap prevents the large cart. The regression test reaches checkout with an eligible budget and verifies that its first approval creates zero orders.
