# Krikbuzz Live 🏏

A real-time, mobile-first cricket match centre built with **React (JavaScript + Tailwind CSS + PWA)**, **Python (FastAPI + native WebSockets)**, **MongoDB (via Motor)** with a zero-config **persistent SQLite fallback**, optional **Redis Pub/Sub scaling**, and **grounded AI commentary, moderation, and match Q&A**.

For the component diagram, data model, and design trade-offs, see [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Architecture

```mermaid
flowchart LR
    Client["React PWA Client<br/>(Mobile-First + Offline Cache)"]
    LB["Nginx Load Balancer<br/>(docker-compose)"]
    API1["FastAPI Instance 1<br/>(REST + WS Hub + Demo Simulator)"]
    API2["FastAPI Instance 2<br/>(REST + WS Hub)"]
    Redis["Redis<br/>(Pub/Sub + Rate Limiter)"]
    DB["MongoDB<br/>(or SQLite local fallback)"]
    LLM["LLM Provider<br/>(Gemini / Groq / OpenRouter / OpenAI<br/>or Grounded Fallback)"]

    Client <-->|"HTTP + /ws?matchId=demo&since=seq"| LB
    LB <--> API1
    LB <--> API2
    API1 <--> Redis
    API2 <--> Redis
    API1 <--> DB
    API2 <--> DB
    API1 -.->|"Async non-blocking"| LLM
```

---

## Core Features Implemented

- **M1 · Auth & Roles**: Secure `scrypt` password hashing with random salt, HS256 JWT (`PyJWT`), public signup always assigns `fan`, server-enforced `admin` guard on `/api/matches/:id/simulate`.
- **M2 · Live Feed & Accurate Cricket Scorecard**: Atomic monotonically increasing `seq` per match, fair vs extra deliveries (wides/no-balls never increment legal overs; byes/leg-byes count as legal balls but aren't charged to bowlers), exact run rate, strike rate, economy, partnership, and fall of wickets.
- **M3 · Realtime Fan-Out & Race-Free Reconnect Replay**: WebSocket hub at `/ws?matchId=<id>&since=<seq>` using per-connection buffering during DB replay + `seq` deduplication so zero balls are missed or duplicated. Per-client bounded `asyncio.Queue` writer prevents slow consumers from stalling fan-out.
- **M4 · Over Predictions & Live Leaderboard**: Predict `0-5`, `6-10`, or `11+` runs for the upcoming over. Locked once the over begins (`409`), unique per fan/over/innings/cycle (`409`), automatically scored when the over ends (`10` exact, `3` adjacent, `0` otherwise), live WebSocket leaderboard broadcast.
- **M5 · Fan Chat**: Realtime WebSocket chat per match with sliding-window rate limit (**5 messages / 10 seconds → HTTP 429** with `Retry-After`) and two-layer AI moderation (deterministic obfuscation-aware safety filter + LLM semantic check → **HTTP 422**).
- **M6 · Grounded AI**:
  - **One-line live ball commentary** generated asynchronously after broadcast (never blocks the live feed), strictly grounded in delivery facts.
  - **"Ask the Match"** answers stats questions strictly from stored deliveries, runs a post-generation numeric grounding verifier, and refuses out-of-scope questions (weather, pitch, career stats, ball speed, odds).
- **M7 · Product Quality**: Mobile-first dark broadcast UI, loading skeletons, empty/error states, `aria-live` score & wicket announcements, keyboard focus states, single-thumb mobile tab bar.
- **G1 · Multi-Instance Scaling**: Redis Pub/Sub adapter wired through `MatchHub` + ready-to-run `docker-compose.yml` with **2 FastAPI instances + MongoDB + Redis + Nginx**.
- **G2 · AI Innings Summary**: Automatically generates and broadcasts 3 grounded highlights when each innings concludes.
- **Bonus**:
  - **PWA offline scorecard** (`manifest.webmanifest`, `sw.js`, `localStorage` snapshot cache).
  - **Browser wicket notifications** (opt-in bell toggle in header).
  - **Voice "Ask the Match"** (Web Speech API microphone button).

---

## Required API Contract

| Method & Path | Auth | Description |
| --- | --- | --- |
| `GET /api/health` | Public | `{ "status": "ok", "db", "pubsub", "aiProvider", ... }` |
| `POST /api/auth/signup` | Public | `{ email, password, name }` → `{ token, user }` (role: `fan`) |
| `POST /api/auth/login` | Public | `{ email, password }` → `{ token, user }` |
| `GET /api/matches` | Public | List matches with live scorecards & prediction windows |
| `GET /api/matches/:id/balls?since=<seq>` | Public | `{ "balls": [...] }` every ball strictly after `seq` |
| `WS /ws?matchId=<id>&since=<seq>` | Public | Replays missed balls (`"type": "ball"`, increasing `"seq"`), then live events |
| `POST /api/matches/:id/predictions` | Bearer | `{ innings, over, bucket }` where `bucket` ∈ `0-5`, `6-10`, `11+` |
| `GET /api/matches/:id/leaderboard` | Optional | Live ranked leaderboard + caller's picks if authenticated |
| `POST /api/matches/:id/chat` | Bearer | `{ text }` — rate-limited (`429`) & AI moderated (`422`) |
| `POST /api/matches/:id/ask` | Public | `{ question }` → `{ "answer": "...", "grounded": true, "refused": bool }` |
| `POST /api/matches/:id/simulate` | Admin | `{ count?, outcome?, paused?, reset_cycle? }` (`403` for fans) |

Default seeded dev admin account (configurable via `ADMIN_EMAIL` / `ADMIN_PASSWORD`):
- **Email**: `admin@krikbuzz.live`
- **Password**: `AdminPass123!`

---

## Quick Start (Local Development)

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# Optional: set GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY / OPENAI_API_KEY
# Optional: set MONGODB_URL (auto-falls back to persistent SQLite if local mongod isn't running)
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The always-live `demo` match automatically bowls a delivery every **2.5 seconds** and loops continuously while keeping `seq` strictly increasing.

Run the backend and frontend in separate terminals. The Vite development server proxies `/api` and `/ws` to the backend on port 8000. For a separately hosted backend, set `VITE_API_URL` and, if needed, `VITE_WS_URL` when building the frontend.

### Environment configuration

Copy [`backend/.env.example`](backend/.env.example) to `backend/.env` before starting the API. The example is suitable for local development; never commit real credentials.

| Settings | Purpose |
| --- | --- |
| `MONGODB_URL`, `MONGODB_DB` | MongoDB connection and database. |
| `USE_SQLITE_FALLBACK`, `SQLITE_PATH` | Allow and locate the persistent local SQLite fallback. |
| `JWT_SECRET`, `JWT_EXPIRE_HOURS` | Signing secret and token lifetime. Set a unique secret outside development. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ADMIN_NAME` | Credentials used when seeding the admin account. Change the defaults outside development. |
| `REDIS_URL` | Optional shared pub/sub and chat rate limiting. |
| `ENABLE_SIMULATOR`, `SIM_INTERVAL_SECONDS`, `DEMO_MATCH_OVERS` | Control the demo match. |
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY` | Optional model provider credentials; corresponding model settings are in the example. |
| `CORS_ORIGINS` | Comma-separated browser origins allowed to call the API. |

### Test logins

The default seeded development admin is `admin@krikbuzz.live` / `AdminPass123!`. The seed runs only if that email does not already exist; changing the environment password does not update an existing account. To test as a fan, create an account using the signup form; public signup always assigns the `fan` role. No fan account is seeded by default.

### 3. Scaled Multi-Instance Mode (Docker Compose: MongoDB + Redis + 2 APIs + Nginx)

```bash
docker compose up --build
```

Open `http://localhost:8080`. `api-1` runs the demo simulator and publishes events via Redis Pub/Sub so WebSocket clients connected to either `api-1` or `api-2` receive every ball simultaneously.

---

## Running Tests

### Contract, Unit & Integration Tests (pytest)
```powershell
backend\.venv\Scripts\pytest.exe backend\tests\test_api.py -v
```

### 50-Client Realtime WebSocket Fan-Out & Reconnect Replay Test
Start the backend on `http://127.0.0.1:8000`, then run:
```powershell
backend\.venv\Scripts\python.exe backend\tests\load_test_ws.py --url http://127.0.0.1:8000 --clients 50 --balls 5
```

## Feature status

| Feature | Status |
| --- | --- |
| Authentication and admin simulator controls | Implemented; public signup creates fans. |
| Live scorecard, ball feed and reconnect replay | Implemented; WebSocket replay is capped at 5,000 stored balls per connection. |
| Predictions, scoring and leaderboard | Implemented for match cycles and overs. |
| Fan chat | Implemented with moderation and rate limiting. |
| Commentary, innings summaries and Ask the Match | Implemented with optional model providers and deterministic fallbacks. |
| PWA offline scorecard, notifications and voice input | Implemented; browser support and permissions affect notifications and voice input. |
| Multi-instance fan-out | Implemented with Redis; the Compose configuration runs one automatic simulator. |

## AI usage log

The application uses AI in the following features. This is a record of runtime integration, not a claim about AI tools used during development; a development prompt or tool history is not available in this repository.

| Use | Input and behavior | Fallback |
| --- | --- | --- |
| Ball commentary | Delivery facts generate a short line asynchronously after the live ball broadcast. | Deterministic commentary. |
| Innings summary | Innings statistics generate a headline and highlights asynchronously. | Deterministic summary. |
| Chat moderation | Rules run first; an available model can perform an additional semantic check. | Local rules when a model is unavailable. |
| Ask the Match | Match facts ground answers; out-of-scope questions are refused and numeric claims are verified. | Deterministic answer if no provider is available or verification fails. |

The first configured provider is selected in this order: Gemini, Groq, OpenRouter, OpenAI. With no key configured, the service uses its local grounded fallback. `/api/health` reports the selected provider. Model requests send the relevant delivery, match facts, or chat text to the configured provider.

---

## Walkthrough Notes

1. **How does a reconnecting fan get missed balls without gaps or duplicates?**
   When `/ws?matchId=demo&since=N` connects, the server **first registers the socket in the hub in `replaying=True` mode**, buffering any arriving live balls in memory. Only *then* does it query stored balls with `seq > N` sorted ascending, enqueue them in order, flush the live buffer while skipping any ball with `seq <= highestSentSeq`, and flip `replaying=False`. Because the register happens before the DB read, a ball bowled mid-replay can never slip through the crack or arrive out of order.

2. **How do we stop the AI from inventing stats?**
   Three layers: (a) deterministic out-of-scope guardrail blocks questions about unrecorded data (weather, pitch, career stats, ball speed, odds) before any LLM call; (b) the LLM only receives a compact `MatchFacts` JSON snapshot computed directly from persisted balls; (c) a **post-generation numeric verifier** extracts every number from the LLM's answer and rejects it if any number does not appear in `MatchFacts` (falling back to the exact deterministic answer). Commentary is generated strictly from the single delivery JSON and asynchronously so it never stalls the live feed.

3. **What breaks first at 100,000 concurrent fans (and how to fix it)?**
   - **First bottleneck: single-process WebSocket fan-out & memory** (file descriptors, per-connection Python coroutines/queues, JSON serialization repeated 100k times). Fix: horizontally scale stateless gateway nodes behind L7 load balancing, pre-serialize each ball JSON string *once* per match per tick before fanning out, and offload pub/sub fan-out to Redis Streams / Kafka / NATS or managed edge fan-out (e.g., Cloudflare Durable Objects / Pusher / Centrifugo).
   - **Second bottleneck: DB reads during reconnect storms ("thundering herd")** when a stadium network blips and 50k clients reconnect with `since=seq` simultaneously. Fix: serve recent tail replay (last ~500 balls) from an in-memory/Redis ring buffer or CDN-cached chunked replay endpoints, plus jittered exponential backoff on the client.
   - **Third bottleneck: write contention / rate-limiter round-trips** on chat and predictions. Fix: batch score prediction settlements via async workers/queues and enforce rate limits with Redis Lua scripts or edge middleware.
