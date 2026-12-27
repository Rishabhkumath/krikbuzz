# Krikbuzz architecture

Krikbuzz is a real-time cricket match centre. Its React PWA renders the match experience, while a FastAPI service owns match state, persistence, authentication, live fan-out, and AI-assisted features.

## System overview

```mermaid
flowchart LR
    Browser[React PWA\nVite + Tailwind] -->|HTTPS REST| Proxy[Nginx]
    Browser <-->|WebSocket /ws| Proxy
    Proxy --> API1[FastAPI instance 1\nREST + WebSocket + simulator]
    Proxy --> API2[FastAPI instance 2\nREST + WebSocket]
    API1 <--> Mongo[(MongoDB)]
    API2 <--> Mongo
    API1 <-->|Pub/Sub + shared rate limits| Redis[(Redis)]
    API2 <-->|Pub/Sub + shared rate limits| Redis
    API1 -. grounded requests .-> LLM[Optional LLM provider]
    API2 -. grounded requests .-> LLM
```

`docker-compose.yml` runs the two API instances behind Nginx. Only `api-1` enables the demo simulator, avoiding duplicate deliveries; Redis distributes resulting events to clients connected to either instance. For local development, MongoDB can be unavailable: the repository automatically uses a persistent SQLite database instead. Redis is also optional, with in-process fan-out and rate limiting as fallbacks.

## Components

| Component | Responsibilities |
| --- | --- |
| `frontend/` | React single-page PWA, scorecard/feed UI, authentication state, predictions, chat, and Ask Match UI. The service worker and local storage provide cached/offline scorecard support. |
| `backend/app/main.py` | FastAPI application, lifecycle wiring, REST/WebSocket endpoints, CORS, and dependency access through `app.state`. |
| `backend/app/simulator.py` | `MatchEngine`: serializes delivery generation per match, calculates snapshots, settles predictions, publishes live events, and schedules non-blocking AI work. |
| `backend/app/repository.py` | Storage abstraction plus MongoDB and SQLite implementations. It persists users, matches, deliveries, predictions, chat, and innings summaries. |
| `backend/app/pubsub.py` | `MatchHub`: local WebSocket connections, bounded per-client writer queues, replay buffering, and optional Redis Pub/Sub transport. |
| `backend/app/ai.py` | Provider selection plus grounded commentary, moderation, innings summaries, and match Q&A with deterministic fallbacks. |
| `backend/app/security.py` / `ratelimit.py` | Password hashing, JWT authentication/roles, and chat sliding-window rate limiting. |

## Request and event flows

### Initial page load

1. The PWA fetches match metadata, scorecard snapshots, ball history, chat, and leaderboard over `/api`.
2. It opens `/ws?matchId=<id>&since=<last-seq>` and sends periodic `ping` heartbeats.
3. The server returns all stored balls after `since`, then a `sync` payload containing the latest scorecard and prediction window.
4. Thereafter the client updates from live `ball`, `commentary`, `chat`, `leaderboard`, `innings_summary`, and `cycle_reset` events.

### Delivery processing

```mermaid
sequenceDiagram
    participant Engine as MatchEngine
    participant Repo as Repository
    participant Hub as MatchHub / Redis
    participant Client as WebSocket client
    participant AI as AI service

    Engine->>Repo: allocate monotonic seq and store delivery
    Engine->>Engine: compute scorecard and prediction window
    Engine->>Repo: score completed-over predictions
    Engine->>Hub: publish ball immediately
    Hub-->>Client: ball event
    Engine->>Hub: publish leaderboard when settled
    Engine-->>AI: start commentary/summary task asynchronously
    AI->>Repo: save generated commentary or summary
    AI->>Hub: publish commentary or innings_summary
    Hub-->>Client: enrichment event
```

The `MatchEngine` uses an `asyncio.Lock` per match around delivery creation. Each persisted delivery gets a match-wide, strictly increasing `seq`; match cycles can reset the scorecard but never reset that sequence.

### Reconnect correctness

The WebSocket hub registers a reconnecting client in **replaying** mode before querying the database. Live events received during the query are buffered. It then sends persisted balls in ascending sequence order, flushes buffered events while dropping ball sequences already sent, and finally emits `sync`. This closes the replay/live race without duplicate ball events.

Slow clients have a bounded queue of 500 events, so one blocked socket does not delay delivery fan-out to other fans.

## Data model and consistency

The repository exposes the same logical entities for MongoDB and SQLite. Relationships below are application-level references; the diagram does not imply database foreign-key enforcement.

```mermaid
erDiagram
    USER ||--o{ PREDICTION : submits
    USER ||--o{ CHAT_MESSAGE : writes
    MATCH ||--o{ BALL : records
    MATCH ||--o{ PREDICTION : receives
    MATCH ||--o{ CHAT_MESSAGE : contains
    MATCH ||--o{ INNINGS_SUMMARY : has
    MATCH ||--|| COUNTER : sequences
```

| Entity | Identity and notable data |
| --- | --- |
| User | ID, unique email, name, password hash, role, creation time. |
| Match | ID, teams and match metadata, status, current cycle. |
| Ball | Match ID and sequence; cycle, innings, over, delivery facts and commentary. |
| Counter | Per-match sequence counter used to allocate delivery numbers. |
| Prediction | ID, user and match IDs, cycle, innings, over, bucket, settlement status and points. |
| Chat message | ID, match and user IDs, display name, role, text and creation time. |
| Innings summary | Match ID, cycle and innings; score, headline and highlights. |

Scorecards and prediction windows are computed from match metadata and the current cycle's stored deliveries rather than stored as independent authoritative records.

MongoDB is the production store. Important unique indexes enforce:

- user email uniqueness;
- one match record per ID;
- one delivery per `(matchId, seq)`;
- one prediction per user, match cycle, innings, and over;
- one saved innings summary per match cycle and innings.

SQLite implements the same repository contract for a zero-configuration local fallback. The health endpoint reports the active storage and pub/sub modes.

## Design trade-offs

| Choice | Benefit | Cost or limitation |
| --- | --- | --- |
| Recompute snapshots from deliveries | One delivery history drives scorecards and replay. | Reads and computation grow with the number of balls in a cycle. |
| Redis Pub/Sub for live fan-out | Simple horizontal distribution across API instances. | Pub/Sub is transient; reconnect replay depends on the database, and Redis failure falls back to instance-local delivery. |
| SQLite and in-memory fallbacks | Local development works with fewer services. | Local files and in-process state are not shared across instances. |
| Bounded socket queues | A slow client cannot block fan-out to others. | Events can be skipped when a queue fills; reconnect replay is bounded to 5,000 stored balls. |
| Async AI enrichment | Ball broadcasts do not wait for a model response. | Commentary and summaries arrive later and can fail independently. |
| Per-process match locks | Simple serialization within one API process. | Locks do not coordinate multiple writers across instances; the Compose setup enables only one automatic simulator. |

## Security and AI boundaries

- Public signup always creates the `fan` role; only the seeded/configured account is an `admin`.
- Passwords use salted `scrypt`; APIs use signed, expiring JWT bearer tokens.
- Admin simulation controls are server-side role protected.
- Chat is rule-moderated before consuming quota, rate-limited per user and match, then optionally semantically moderated by an LLM.
- AI commentary receives delivery facts; Ask Match is derived from the persisted match snapshot. Out-of-scope questions are refused and generated numeric claims are checked against known facts, with deterministic fallbacks if a provider is absent or unsuitable.

## Deployment modes

| Mode | Services | Notes |
| --- | --- | --- |
| Local development | Vite + one FastAPI process | SQLite fallback and in-memory WebSocket hub work without MongoDB or Redis. |
| Docker Compose | Nginx, two FastAPI instances, MongoDB, Redis | Nginx proxies `/api` and upgrades `/ws`; Redis enables cross-instance fan-out and shared chat limits. |
| Render blueprint | One FastAPI web service | Defined in `render.yaml`; configure managed MongoDB/Redis and the relevant environment variables for production-scale operation. |

## Operational notes

- `GET /api/health` exposes the active database backend, pub/sub mode, AI provider, instance ID, socket count, and simulator state.
- Persisted delivery replay is limited to 5,000 balls per WebSocket connection and REST ball requests default to 2,000 (maximum 5,000).
- Redis Pub/Sub is suitable for current live fan-out but does not itself retain replay data; the database remains the source of truth for reconnects.
- For substantially larger audiences, move recent replay to a cache/stream, pre-serialize hot events, and use a managed or dedicated realtime fan-out layer.
