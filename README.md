<div align="center">

# 🚌 TrackLine — GPS Vehicle Tracking API

**FastAPI backend that ingests live GPS data from buses (MQTT or REST), stores it in MySQL, assigns every user a route and vehicle, and serves them securely to the Flutter app.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?logo=mysql&logoColor=white)
![MQTT](https://img.shields.io/badge/MQTT-Mosquitto-660066?logo=eclipsemosquitto&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)
![Alembic](https://img.shields.io/badge/migrations-Alembic-6BA81E)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Auth](https://img.shields.io/badge/auth-JWT%20(HS256)-000000?logo=jsonwebtokens&logoColor=white)
![Tests](https://img.shields.io/badge/tests-146%20passing-brightgreen)

[Features](#-features) · [Architecture](#-architecture) · [Database](#-database-design) · [Auth](#-authentication--authorization) · [Assignment](#-route--vehicle-assignment-logic) · [GPS flow](#-gps-data-flow) · [API](#-api-endpoints) · [Setup](#-getting-started) · [Troubleshooting](#-troubleshooting)

</div>

> **Companion repository:** the Flutter mobile/web client lives in [`gps-tracker-app`](https://github.com/Da-ya7/gps-tracker-app).

---

## 📸 Screenshots

> Screenshots below come from the Flutter client talking to this API. Replace the placeholder files in `docs/screenshots/` with your own captures (see the [screenshot checklist](#screenshot-checklist)).

| Swagger UI (`/docs`) | Live tracking (client) |
|---|---|
| ![Swagger UI](docs/screenshots/swagger.png) | ![Live tracking](docs/screenshots/live-tracking.png) |

| MQTT → DB (simulator logs) | MySQL tables |
|---|---|
| ![Simulator](docs/screenshots/simulator-logs.png) | ![MySQL tables](docs/screenshots/mysql-tables.png) |

---

## ✨ Features

- 🔐 **Multi-user authentication** — signup + login, bcrypt password hashing, short-lived JWT access tokens.
- 🧭 **Route & vehicle assignment** — each user gets exactly one route and one vehicle, enforced **in the backend** (not only in the app).
- 📡 **GPS ingestion over MQTT (preferred) and REST** — validated, idempotent, tolerant of duplicate and out-of-order messages.
- 🗺️ **Latest location + full history** per vehicle, with time-range filtering and pagination.
- ⏱️ **Route progress & ETA** — percent complete, distance remaining, ETA, off-route and arrival detection.
- 🛡️ **Security by design** — per-user authorization, auth rate limiting, constant-time key comparison, no secrets in the repo.
- 🐳 **Docker Compose** for MySQL + Mosquitto, an opt-in **GPS simulator** service, and a hardened production template.
- 🧪 **146 automated tests** (auth, authorization, ingestion, MQTT, simulator, route progress, signup/selection).

---

## 🏗 Architecture

```mermaid
flowchart LR
    subgraph Vehicles
        SIM["GPS Simulator<br/>(or real device)"]
    end

    SIM -- "MQTT publish<br/>vehicles/{code}/gps" --> BROKER[("Mosquitto<br/>MQTT broker")]
    DEV["REST client / device"] -- "POST /api/v1/gps<br/>X-API-Key" --> API

    BROKER -- "subscribe<br/>vehicles/+/gps" --> SUB["MQTT subscriber<br/>(FastAPI lifespan)"]

    subgraph FastAPI["FastAPI application"]
        SUB --> ING["GPS ingest service"]
        API["API routers<br/>auth · me · routes · vehicles · gps"] --> SVC["Services"]
        ING --> REPO["Repositories"]
        SVC --> REPO
    end

    REPO --> DB[("MySQL 8")]
    APP["Flutter app"] -- "REST + JWT" --> API
```

### Layered design

| Layer | Folder | Responsibility |
|---|---|---|
| **API (routers)** | `app/api/v1/` | HTTP concerns only: validation, status codes, dependency wiring |
| **Services** | `app/services/` | Business rules: authentication, assignment, GPS ingest, tracking, route progress |
| **Repositories** | `app/repositories/` | All SQL/ORM queries |
| **Models** | `app/models/` | SQLAlchemy 2.0 tables, constraints and indexes |
| **Schemas** | `app/schemas/` | Pydantic request/response models (never expose password hashes) |
| **Core** | `app/core/` | Settings, JWT/bcrypt security, dependencies, rate limiter |
| **MQTT** | `app/mqtt/` | Subscriber lifecycle, topic/payload validation |

Routers never touch the database directly; services never build HTTP responses. This keeps each layer testable in isolation.

<details>
<summary><b>📁 Project structure</b></summary>

```text
gps-tracker-api/
├── app/
│   ├── main.py                    # app factory, lifespan, health endpoints
│   ├── api/v1/                    # auth.py · me.py · routes.py · vehicles.py · gps.py
│   ├── core/                      # config.py · security.py · deps.py · rate_limit.py
│   ├── db/                        # base.py · session.py
│   ├── models/                    # user · route · route_point · vehicle · assignment · gps
│   ├── schemas/                   # auth · user · route · vehicle · assignment · gps
│   ├── repositories/              # user · assignment · routes · gps
│   ├── services/                  # auth · assignment · route · gps_ingest · gps_tracking · route_progress
│   └── mqtt/subscriber.py
├── alembic/versions/              # 3 migrations
├── scripts/
│   ├── seed.py                    # demo users, routes, vehicles, assignments
│   └── gps_simulator.py           # publishes GPS along route points to MQTT
├── mosquitto/                     # dev + production broker configs, ACL
├── tests/                         # 146 tests
├── Dockerfile
├── docker-compose.yml             # MySQL + Mosquitto (+ simulator profile)
├── docker-compose.prod.yml        # hardened production template
└── .env.example
```

</details>

---

## 🗄 Database design

MySQL 8, SQLAlchemy 2.0 models, schema managed by **Alembic migrations**.

```mermaid
erDiagram
    USERS ||--o| ASSIGNMENTS : "has one"
    ROUTES ||--o{ ASSIGNMENTS : "chosen in"
    VEHICLES ||--o{ ASSIGNMENTS : "serves"
    ROUTES ||--o{ VEHICLES : "operated on"
    ROUTES ||--|{ ROUTE_POINTS : "polyline"
    VEHICLES ||--o| VEHICLE_LATEST_LOCATION : "latest"
    VEHICLES ||--o{ GPS_HISTORY : "history"

    USERS {
        int id PK
        string email UK
        string password_hash
        string name
        bool is_active
        datetime created_at
    }
    ROUTES {
        int id PK
        string name
        text description
        string start_name
        string end_name
    }
    ROUTE_POINTS {
        int id PK
        int route_id FK
        int seq "UK with route_id"
        decimal lat
        decimal lng
    }
    VEHICLES {
        int id PK
        string code UK "BUS-001"
        string plate UK
        string mqtt_id UK
        int route_id FK "nullable"
    }
    ASSIGNMENTS {
        int id PK
        int user_id FK, UK "one per user"
        int route_id FK
        int vehicle_id FK
    }
    VEHICLE_LATEST_LOCATION {
        int vehicle_id PK, FK
        decimal lat
        decimal lng
        decimal speed
        datetime ts
        datetime updated_at
    }
    GPS_HISTORY {
        bigint id PK
        int vehicle_id FK
        decimal lat
        decimal lng
        decimal speed
        datetime ts
        string idempotency_key UK
    }
```

### Key design decisions

| Decision | Why |
|---|---|
| `assignments.user_id` is **UNIQUE** | Database-level guarantee: one route + vehicle per user, even under concurrent requests |
| `vehicles.route_id` | A vehicle belongs to a route; many users can ride the same bus (shared vehicles) |
| Separate **`vehicle_latest_location`** and **`gps_history`** | O(1) "where is my bus now?" reads; append-only history for playback and analytics |
| Index `(vehicle_id, ts)` on history | Fast time-range queries and pagination per vehicle |
| `DECIMAL(9,6)` coordinates + `CHECK` constraints | Exact storage (~0.1 m) and range validation (`lat ∈ [-90, 90]`, `lng ∈ [-180, 180]`) in the DB itself |
| `DATETIME(3)` stored as **naive UTC** | Millisecond precision; the API always returns timezone-aware UTC |
| `gps_history.idempotency_key` **UNIQUE** | Duplicate deliveries of the same reading (MQTT QoS 1 re-delivery) are ignored |
| Status is **computed**, not stored | `online` if the latest fix is newer than `GPS_ONLINE_THRESHOLD_SECONDS`, else `offline` — never stale |

### Migrations

```text
6456062601dd  create GPS tracking database tables
2f3a5c9e8b41  add GPS history idempotency key
7c91e43a2d10  route vehicles and shared assignments   ← vehicles.route_id, signup support
```

> **Important:** the app does **not** create tables at startup. Run `alembic upgrade head` ([setup step 5](#5-create-the-tables-migrations)).

---

## 🔐 Authentication & authorization

### Authentication

| Item | Implementation |
|---|---|
| Passwords | bcrypt via passlib; 8–72 UTF-8 bytes enforced (bcrypt limit), must differ from the email |
| Tokens | JWT, `HS256`, `sub` / `iat` / `exp` required, lifetime = `ACCESS_TOKEN_EXPIRE_MINUTES` (max 60) |
| Login | `POST /api/v1/auth/login` → bearer token. Unknown email and wrong password return the **same 401**, and the unknown-email path still performs a dummy hash check (no timing leak) |
| Signup | `POST /api/v1/auth/register` → creates the account and returns a token (auto-login). Emails are lower-cased; duplicates return `409` |
| Rate limiting | Login and signup: **5 requests / minute / IP** → `429` with `Retry-After` (configurable) |
| GPS REST ingestion | Separate shared secret in the `X-API-Key` header, compared in constant time |

### Authorization — the core business rule

**Ownership is never read from the request.** Every `/me/*` endpoint resolves the vehicle and route from the `assignments` row of the user in the verified JWT:

```text
JWT.sub ─► users.id ─► assignments (user_id) ─► route_id, vehicle_id ─► data
```

- Passing another user's `route_id`, `vehicle_id` or `user_id` as a query parameter changes nothing.
- `GET /api/v1/vehicles/{id}` returns **403** if the vehicle belongs to someone else, **404** if it does not exist.
- `GET /api/v1/routes` (the route picker) returns only a catalog — name, endpoints, counts. **No coordinates and no user data.**
- A user with no assignment gets **404** on `/me/*` — the app uses this signal to open the "Choose route" screen.

Example: User A on **Route A / BUS-001** can only see Route A and BUS-001; User B on **Route B / BUS-002** can only see Route B and BUS-002.

---

## 🧭 Route / vehicle assignment logic

```mermaid
flowchart TD
    A([User signs up or logs in]) --> B{Has assignment?}
    B -- Yes --> Z([/me/* endpoints work])
    B -- No --> C["GET /routes<br/>(catalog)"]
    C --> D["POST /me/assignment<br/>{ route_id }"]
    D --> E{Route exists?}
    E -- No --> E1[404 Route not found]
    E -- Yes --> F{Already assigned?}
    F -- Yes --> F1[409 Route already selected]
    F -- No --> G{Vehicle on that route?}
    G -- No --> G1[409 No vehicle available]
    G -- Yes --> H["Pick the vehicle with the<br/>fewest current users<br/>(tie → lowest id)"]
    H --> I["INSERT assignment<br/>(UNIQUE user_id)"]
    I --> Z
```

- A vehicle **belongs to a route** (`vehicles.route_id`); users choose a **route**, the backend picks the **vehicle**.
- Vehicle choice is load-balanced: fewest assigned users first, lowest id as tie-breaker, with the route's vehicles locked (`FOR UPDATE`) during selection.
- Double-submits and races are caught by `UNIQUE(user_id)` and returned as `409`, never `500`.
- The selection is one-time; there is no endpoint to change it (see [limitations](#-known-limitations)).

---

## 📡 GPS data flow

```mermaid
sequenceDiagram
    participant V as Vehicle / Simulator
    participant B as Mosquitto
    participant S as MQTT subscriber
    participant I as Ingest service
    participant DB as MySQL
    participant A as Flutter app

    V->>B: PUBLISH vehicles/BUS-001/gps (QoS 1)
    B->>S: deliver message
    S->>S: validate topic + JSON payload
    S->>I: GPSData
    I->>DB: INSERT gps_history (idempotent)
    I->>DB: UPSERT vehicle_latest_location (only if newer)
    A->>DB: GET /me/vehicle/location (via API, every 5 s)
    DB-->>A: latest fix + status + route progress
```

### MQTT

- **Topic:** `vehicles/{vehicle_code}/gps` — the API subscribes to `vehicles/+/gps` with QoS 1.
- **Payload** (JSON, timestamp **must** include a timezone):

```json
{
  "vehicle_id": "BUS-001",
  "lat": 12.949024,
  "lng": 80.209334,
  "speed": 35.0,
  "timestamp": "2026-12-02T06:32:24Z"
}
```

### Validation and guarantees

- `vehicle_id` in the payload **must equal** the vehicle code in the topic; unknown vehicles are rejected.
- `lat ∈ [-90, 90]`, `lng ∈ [-180, 180]`, `speed ≥ 0`, no `NaN`/`Infinity`, unknown fields rejected.
- Timestamps more than **5 minutes in the future** are rejected; values are normalized to UTC with millisecond precision.
- A bad message is logged and dropped — it can never crash the subscriber loop.
- **History** is append-only and idempotent; **latest location** is only overwritten by a *newer* timestamp, so late/out-of-order messages cannot move a bus backwards.

### REST alternative

`POST /api/v1/gps` accepts the same body with an `X-API-Key` header and returns `202 Accepted`.

### GPS simulator

`scripts/gps_simulator.py` reads each vehicle's route points from MySQL, interpolates along the polyline at a random speed (default 15–45 km/h) and publishes every 2 seconds — one worker per **vehicle** (shared buses are not simulated twice). It never invents coordinates outside the route.

---

## ⏱ Route progress & ETA

`GET /api/v1/me/vehicle/location` includes a nullable `route_progress` object computed from the vehicle's latest fix and the assigned route polyline:

- Project the GPS point onto the nearest route segment → distance travelled and remaining.
- `percent` = travelled ÷ total; `off_route` if farther than `ROUTE_OFF_ROUTE_THRESHOLD_M` (default 150 m); `arrived` within `ROUTE_ARRIVAL_THRESHOLD_KM` (default 0.1 km).
- ETA = remaining distance ÷ recent average speed. ETA is `null` when the vehicle is slower than 2 km/h or off route.
- `route_progress` is `null` when the vehicle is offline or has no location.

> Straight-line along the stored route points — not road-snapped.

---

## 🔌 API endpoints

Base path: `/api/v1`. Interactive docs: **`/docs`** (Swagger) and **`/redoc`** — enabled outside production.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `POST` | `/auth/register` | — | Create an account, returns a token |
| `POST` | `/auth/login` | — | Log in, returns a token |
| `GET` | `/auth/me` | Bearer | Current user profile |
| `GET` | `/routes` | Bearer | Route catalog for the route picker |
| `POST` | `/me/assignment` | Bearer | Choose a route; vehicle auto-assigned |
| `GET` | `/me/route` | Bearer | My assigned route with ordered points |
| `GET` | `/me/vehicle` | Bearer | My assigned vehicle |
| `GET` | `/me/vehicle/location` | Bearer | Latest location, status, route progress/ETA |
| `GET` | `/me/vehicle/history` | Bearer | Paginated history (`from`, `to`, `limit`, `offset`) |
| `GET` | `/vehicles/{vehicle_id}` | Bearer | Vehicle by id — only if it is mine (403 otherwise) |
| `POST` | `/gps` | `X-API-Key` | REST GPS ingestion |
| `GET` | `/health/live`, `/health`, `/health/ready` | — | Liveness and readiness (MySQL + MQTT) |

<details>
<summary><b>Request / response examples</b></summary>

**Login**

```http
POST /api/v1/auth/login
{"email": "user1@example.com", "password": "<SEED_DEMO_PASSWORD>"}
```
```json
{"access_token": "<jwt>", "token_type": "bearer"}
```

**Register**

```http
POST /api/v1/auth/register
{"name": "Sam Driver", "email": "sam@example.com", "password": "a-long-password"}
```
→ `201` with the same token body. `409` if the email exists, `422` for a weak password, `429` when rate-limited.

**Route catalog** — `GET /routes`

```json
[
  {"id": 1, "name": "Route A", "description": "…", "start_name": "Dr. Kamakshi Memorial Hospital, Pallikaranai",
   "end_name": "IIT Madras Research Park, Tharamani", "point_count": 3, "vehicle_count": 2}
]
```

**Choose a route** — `POST /me/assignment`

```json
{"route_id": 1}
```
```json
{
  "route":   {"id": 1, "name": "Route A", "start_name": "…", "end_name": "…", "points": [{"seq": 1, "lat": 12.949024, "lng": 80.209334}]},
  "vehicle": {"id": 1, "code": "BUS-001", "plate": "DEMO-001"}
}
```

**Current location** — `GET /me/vehicle/location`

```json
{
  "vehicle_id": "BUS-001",
  "latitude": 12.9696,
  "longitude": 80.2256,
  "speed": 28.4,
  "timestamp": "2026-12-02T06:32:24Z",
  "status": "online",
  "route_progress": {
    "percent": 62.4, "distance_total_km": 14.82, "distance_travelled_km": 9.25,
    "distance_remaining_km": 5.57, "avg_speed_kmh": 28.4, "eta_seconds": 706,
    "eta_at": "2026-12-02T06:44:10Z", "off_route": false,
    "distance_from_route_m": 18.2, "arrived": false
  }
}
```

**History** — `GET /me/vehicle/history?from=2026-12-02T00:00:00Z&to=2026-12-02T12:00:00Z&limit=100&offset=0`

```json
{
  "items": [{"latitude": 12.949024, "longitude": 80.209334, "speed": 31.2, "timestamp": "2026-12-02T06:00:02Z"}],
  "limit": 100,
  "offset": 0
}
```

`from` / `to` must include a timezone; `limit` is 1–1000.

**Error codes**

| Code | Meaning |
|---|---|
| `401` | Missing/invalid/expired token or wrong credentials |
| `403` | Vehicle belongs to another user · inactive user |
| `404` | No assignment yet · route/vehicle not found |
| `409` | Email taken · route already selected · no vehicle on route |
| `422` | Validation error (password, timestamp without timezone, bad range) |
| `429` | Too many auth attempts (`Retry-After` header) |

</details>

---

## 🚀 Getting started

### Prerequisites

| Tool | Version |
|---|---|
| Python | 3.11+ |
| Docker Desktop (with Compose) | recent |
| Git | any |

### 1. Clone

```bash
git clone https://github.com/Da-ya7/gps-tracker-api.git
cd gps-tracker-api
```

### 2. Create a virtual environment and install dependencies

**Windows (PowerShell)**

```powershell
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

**macOS / Linux**

```bash
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements-dev.txt
```

### 3. Configure the environment

```bash
cp .env.example .env          # Windows: Copy-Item .env.example .env
```

Edit `.env` and replace every placeholder. Generate strong secrets with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

| Variable | What to set |
|---|---|
| `SECRET_KEY` | random, ≥ 32 chars (JWT signing) |
| `GPS_INGEST_API_KEY` | a **different** random, ≥ 32 chars |
| `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD` | local development passwords |
| `DATABASE_URL` | `mysql+pymysql://gps_user:<MYSQL_PASSWORD>@127.0.0.1:3306/gps_tracker` |
| `SEED_DEMO_PASSWORD` | 12–72 chars; the password of the 3 demo users |

> If the DB password contains `@` or other reserved URL characters, percent-encode them **in `DATABASE_URL` only** (`@` → `%40`).
> If port `3306` is already used by a local MySQL, set `MYSQL_PORT=3307` and use `:3307` in `DATABASE_URL`.

### 4. Start MySQL and the MQTT broker

```bash
docker compose up -d
docker compose ps          # wait until mysql is "healthy"
```

### 5. Create the tables (migrations)

```bash
alembic upgrade head
alembic current            # → 7c91e43a2d10 (head)
```

### 6. Seed demo data

```bash
python -m scripts.seed
```

Creates 3 users, 2 routes (Chennai), 3 vehicles and their assignments:

| User | Route | Vehicle |
|---|---|---|
| `user1@example.com` | Route A — Dr. Kamakshi Memorial Hospital → IIT Madras Research Park | BUS-001 |
| `user2@example.com` | Route B — Chennai Central → Guindy National Park | BUS-002 |
| `user3@example.com` | Route A | BUS-003 |

Password for all three: the `SEED_DEMO_PASSWORD` you set in `.env`.

### 7. Run the API

```bash
uvicorn app.main:app --reload
```

- API: <http://127.0.0.1:8000>
- Swagger: <http://127.0.0.1:8000/docs>
- Readiness: <http://127.0.0.1:8000/health/ready> → `{"status":"healthy",…}` once MySQL and MQTT are connected

### 8. Start the GPS simulator

In a second terminal (venv activated):

```bash
python -m scripts.gps_simulator
```

…or in Docker:

```bash
docker compose --profile simulator up --build -d gps-simulator
docker compose --profile simulator logs -f gps-simulator
```

### 9. Verify end to end

```bash
# 1. login
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"user1@example.com","password":"<SEED_DEMO_PASSWORD>"}'

# 2. my vehicle location (paste the token)
curl -s http://127.0.0.1:8000/api/v1/me/vehicle/location \
  -H "Authorization: Bearer <access_token>"
```

Expected: `vehicle_id: "BUS-001"`, `status: "online"`, and coordinates that change on every call.

**Authorization check:** log in as `user2@example.com`, then call `GET /api/v1/vehicles/1` (BUS-001's id) → **403**.

Now run the Flutter client: see [`gps-tracker-app`](https://github.com/Da-ya7/gps-tracker-app).

---

## ⚙️ Configuration reference

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `development`, `test` or `production` (production enforces strict validation) |
| `DATABASE_URL` | — | SQLAlchemy URL (`mysql+pymysql://…`) |
| `SECRET_KEY` / `ALGORITHM` | — / `HS256` | JWT signing |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Token lifetime (max 60) |
| `GPS_INGEST_API_KEY` | — | Key for `POST /gps` |
| `MQTT_BROKER_HOST` / `MQTT_BROKER_PORT` | `127.0.0.1` / `1883` | Broker address |
| `MQTT_USERNAME` / `MQTT_PASSWORD` / `MQTT_TLS_CA_CERT` | empty | Broker auth/TLS (required in production) |
| `GPS_ONLINE_THRESHOLD_SECONDS` | `60` | Age after which a vehicle is `offline` |
| `AUTH_RATE_LIMIT_PER_MINUTE` | `5` | Login/signup attempts per IP per window |
| `ROUTE_OFF_ROUTE_THRESHOLD_M` | `150` | Off-route distance in metres |
| `ROUTE_ARRIVAL_THRESHOLD_KM` | `0.1` | Arrival distance in km |
| `GPS_SIMULATOR_PUBLISH_INTERVAL_SECONDS` | `2` | Simulator publish interval |
| `GPS_SIMULATOR_MIN_SPEED_KMH` / `MAX_SPEED_KMH` | `15` / `45` | Simulator speed range |
| `GPS_SIMULATOR_VEHICLES` | empty | Comma-separated vehicle codes; blank = all |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Allowed browser origins |

---

## 🧪 Testing

Tests run against an isolated in-memory SQLite database; they never touch your development MySQL.

```bash
pytest -q
```

Covers: authentication, signup and validation, authorization (cross-user access), route selection and shared vehicles, GPS REST + MQTT ingestion, idempotency, history filtering, simulator, route-progress maths, config validation and health checks.

---

## 🐳 Docker

| File | What it runs |
|---|---|
| `docker-compose.yml` | MySQL 8 + Mosquitto (anonymous, local only) + opt-in `gps-simulator` (`--profile simulator`) |
| `docker-compose.prod.yml` | Hardened template: API + MySQL + Mosquitto over TLS with authentication and ACLs |

For local development the API runs with `uvicorn` on your machine against the Compose services. The `Dockerfile` (multi-stage, non-root user, single worker because the MQTT subscriber must run once) is what the production template builds.

```bash
docker compose down            # stop, keep data
docker compose down -v         # stop and DELETE the database volume
```

The production template is **not deployed anywhere**; it needs real TLS certificates, secrets and an HTTPS reverse proxy before use.

---

## 🛡 Security notes

- No secrets in the repository: `.env` is git-ignored, `.env.example` holds placeholders only. Rotate any credential that was ever shared.
- Passwords are bcrypt-hashed; JWT lifetime is capped at 60 minutes; production mode refuses weak or missing secrets.
- Authorization is derived from the token on the server; IDs from clients are never trusted for ownership.
- Auth endpoints are rate limited; unknown-email logins take the same path as wrong-password logins.
- Local dev MySQL and MQTT are published on host ports for convenience — keep them off public networks.

---

## 🧯 Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Only `alembic_version` exists in the database | Migrations didn't complete. Run `alembic upgrade head` and read the output. Reset an empty dev DB: `DROP DATABASE gps_tracker; CREATE DATABASE gps_tracker;`, then migrate again |
| "Tables are not created when I run the backend" | By design the app never creates tables — only `alembic upgrade head` does |
| `Access denied for user` | Password mismatch between `.env` and the MySQL volume (created with older credentials). Fix the password, or `docker compose down -v` and start again (deletes data) |
| Port `3306` already in use | Local MySQL is running. Set `MYSQL_PORT=3307` in `.env` and in `DATABASE_URL` |
| `/health/ready` returns 503 | MySQL or the broker isn't reachable: `docker compose ps`, check `MQTT_BROKER_HOST` |
| Location is always `offline` | Simulator not running, or `seed` not applied — start `python -m scripts.gps_simulator` |
| Seed fails with a password error | `SEED_DEMO_PASSWORD` must be 12–72 bytes |
| `429 Too many authentication attempts` | Wait for `Retry-After` seconds |
| Flutter on Android emulator can't connect | Use `http://10.0.2.2:8000` and run uvicorn with `--host 0.0.0.0` |

---

## ⚠️ Known limitations

- The chosen route cannot be changed after selection (no unassign/reassign endpoint).
- Route progress uses straight lines between stored route points, not road snapping; demo routes have only 3 points each.
- Anonymous MQTT and a single shared REST API key are development conveniences; production would need per-device credentials.
- JWTs are not revocable and there is no refresh-token flow (60-minute max lifetime).
- There is no admin API for provisioning users, routes or vehicles; the seed script is for development only.

---

## 📝 Screenshot checklist

Capture these and save them under `docs/screenshots/` (keep the names so the README images resolve):

| File | What to capture |
|---|---|
| `swagger.png` | `/docs` page with the endpoint list |
| `live-tracking.png` | Flutter live map screen with BUS-001 moving |
| `simulator-logs.png` | Terminal running `python -m scripts.gps_simulator` |
| `mysql-tables.png` | MySQL Workbench showing the 8 tables and a few `gps_history` rows |

---

<div align="center">

Built for the Full Stack (Flutter + Python) assessment · FastAPI · MySQL · MQTT

</div>