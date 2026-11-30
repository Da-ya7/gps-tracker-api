# GPS Vehicle Tracking API

This project includes the backend foundation, database schema, JWT authentication, assignment-scoped APIs, and Phase 5 GPS tracking. GPS updates can arrive through MQTT or an API-key-protected REST endpoint. The backend stores history, atomically maintains each vehicle's latest location, and exposes assignment-scoped current and historical tracking.

## Technology stack

- Python 3.11+
- FastAPI and Uvicorn
- SQLAlchemy 2.0 and PyMySQL
- Alembic versioned database migrations
- Pydantic Settings
- PyJWT, Passlib/bcrypt, Pydantic email validation, and Paho MQTT
- MySQL 8.0
- Eclipse Mosquitto 2 and Paho MQTT subscriber
- Docker Compose

## Architecture

```text
app/
  core/config.py       Environment and .env configuration
  core/security.py     Password hashing and JWT signing/decoding
  core/deps.py         Database and current-user dependencies
  db/base.py           SQLAlchemy DeclarativeBase
  db/session.py        Shared engine and SessionLocal factory
  models/              User, route, route-point, vehicle, assignment, and GPS tables
  schemas/             Login, user, route, and safe vehicle response schemas
  repositories/        Assignment and GPS database queries
  services/            Authentication, assignment, GPS ingestion and tracking
  api/v1/auth.py       Login and authenticated profile routes
  api/v1/me.py         Current user's assignment, location, and history
  api/v1/vehicles.py   Ownership-checked vehicle lookup by ID
  api/v1/gps.py        API-key-protected REST GPS ingestion
  mqtt/subscriber.py   MQTT lifecycle, topic validation, and ingestion
  main.py              FastAPI app, root endpoint, and database health check
alembic/                Migration environment and versioned schema changes
scripts/seed.py         Idempotent development data setup
scripts/gps_simulator.py Simulates assigned vehicles and publishes route GPS
mosquitto/              Local broker configuration
```

The health endpoint runs `SELECT 1` using the shared SQLAlchemy engine. The engine enables `pool_pre_ping` to detect stale pooled connections and recycles connections after 30 minutes.

## Database schema and migrations

The seven application tables are `users`, `routes`, `route_points`, `vehicles`, `assignments`, `vehicle_latest_location`, and `gps_history`. Uniqueness, foreign keys, coordinate range checks, and the `(vehicle_id, ts)` history index are enforced in the database. Assignment relationships are one-to-one for users and vehicles; a route can have many points and many assignments.

Phase 5 adds a nullable unique `idempotency_key` to `gps_history`. New messages use a SHA-256 key derived from vehicle, normalized timestamp, coordinates, and speed. This lets MySQL reject duplicate deliveries atomically while allowing pre-existing rows to remain null. Identical observations with the same stored timestamp/coordinates/speed are treated as the same event. GPS history still keeps distinct valid timestamps, including out-of-order arrivals.

Apply the Phase 5 migration before running the upgraded API:

```powershell
alembic upgrade head
```

After MySQL is running, apply committed migrations and seed the demo data:

```powershell
alembic upgrade head
python -m scripts.seed
```

The seed script reads `SEED_DEMO_PASSWORD` from the environment when it needs to create demo users. Set a unique local value in `.env`; it must be 12 to 72 UTF-8 bytes and is stored only as a bcrypt hash. Never put the value in source control or use it outside local development.

MySQL `DATETIME` columns do not retain timezone information. The application writes naive UTC values consistently; interpret returned database datetimes as UTC. GPS timestamps use millisecond precision.

## Prerequisites

- Python 3.11 or newer
- Docker Desktop with Docker Compose
- Git (optional)

## Local Python setup (Windows)

From the project directory, create and activate a virtual environment:

```powershell
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, allow scripts for the current user or use Command Prompt:

```cmd
venv\Scripts\activate.bat
```

Install dependencies:

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

The repository's `.env` contains local-only development values and is ignored by Git. To set up another environment, copy `.env.example` to `.env` and replace the placeholder values. Keep real credentials out of source control.

Set `SECRET_KEY` and `GPS_INGEST_API_KEY` to separate cryptographically random values of at least 32 characters before starting the API. Set `SEED_DEMO_PASSWORD` to a unique local password before creating demo users. `ALGORITHM` is restricted to `HS256`, and `ACCESS_TOKEN_EXPIRE_MINUTES` defaults to 60. `GPS_ONLINE_THRESHOLD_SECONDS` defaults to 60. Never reuse database credentials as either key.

| Variable | Purpose |
|---|---|
| `APP_NAME`, `APP_ENV` | API title and environment label |
| `DATABASE_URL` | SQLAlchemy database connection, including credentials |
| `DATABASE_HOST_OVERRIDE`, `DATABASE_PORT_OVERRIDE` | Optional SQLAlchemy URL overrides; Compose sets these for container networking |
| `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD`, `MYSQL_PORT` | MySQL container setup; use development-only values locally |
| `SECRET_KEY`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT signing configuration; algorithm is restricted to HS256 |
| `SEED_DEMO_PASSWORD` | Local seed-account password; required only when the seed script creates users |
| `MQTT_BROKER_HOST`, `MQTT_BROKER_PORT`, `MQTT_USERNAME`, `MQTT_PASSWORD` | MQTT broker address and optional local-development credentials |
| `GPS_INGEST_API_KEY` | Separate API key for REST GPS ingestion |
| `GPS_ONLINE_THRESHOLD_SECONDS` | Age limit for reporting a latest location as online |
| `GPS_SIMULATOR_PUBLISH_INTERVAL_SECONDS` | Simulator interval per vehicle; defaults to 2 seconds |
| `GPS_SIMULATOR_MIN_SPEED_KMH`, `GPS_SIMULATOR_MAX_SPEED_KMH` | Simulator speed range in km/h; defaults to 15–45 |
| `GPS_SIMULATOR_VEHICLES` | Optional comma-separated vehicle codes; blank means all assigned vehicles |
| `GPS_SIMULATOR_DATABASE_RETRY_SECONDS` | Initial database retry delay; later retries use capped exponential backoff |

## Start MySQL and Mosquitto

Start the services in the background:

```powershell
docker compose up -d
```

Check their status and health:

```powershell
docker compose ps
docker compose logs mysql mosquitto
```

MySQL's health check uses `mysqladmin ping`; wait until it reports healthy before checking the API. Data and broker logs are persisted in named Docker volumes. To stop the services without deleting data:

```powershell
docker compose down
```

### MySQL configuration

Compose reads `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, and `MYSQL_ROOT_PASSWORD` from `.env`. `MYSQL_PORT` selects the host port (default `3306`), while MySQL listens on `3306` inside the container. If another local MySQL server is using port `3306`, choose a free host port and update both `MYSQL_PORT` and the port in `DATABASE_URL`. The application connection URL is:

```text
mysql+pymysql://gps_user:<local-password>@127.0.0.1:3306/gps_tracker
```

Use development-only credentials locally. Production deployments must supply managed secrets and must not use the example credentials.
If a database password contains reserved URL characters (such as `@`), percent-encode them in `DATABASE_URL` (for example, `@` becomes `%40`). Compose's separate `MYSQL_PASSWORD` value remains the original unencoded password.

### MQTT configuration

When FastAPI runs on the host, the broker listens on `localhost:1883`; set `MQTT_BROKER_HOST=127.0.0.1`. If FastAPI is later run as a Compose service, use `MQTT_BROKER_HOST=mosquitto` so the API connects to the broker by its Compose service name. `MQTT_USERNAME` and `MQTT_PASSWORD` are optional for local anonymous development. Anonymous access is enabled only to simplify local development. **Production must require broker authentication and topic ACLs.**

The subscriber connects during FastAPI startup, subscribes to `vehicles/+/gps`, and is stopped during shutdown. Paho runs its network callbacks on its own thread; each message is processed with its own SQLAlchemy session and does not block the FastAPI event loop. Paho's reconnect loop retries after broker connection failures.

GPS timestamps must include a timezone. The API normalizes them to UTC, stores naive UTC values in MySQL `DATETIME(3)`, and rejects timestamps more than five minutes in the future. Convert stored `DATETIME` values back to UTC when returning them to clients.

### GPS simulator

The simulator reads vehicle assignments and their route points from MySQL, orders points by `route_points.seq`, and skips vehicles whose assigned route has fewer than two usable points. It interpolates along route segments using elapsed time and a configurable speed in km/h; it does not invent coordinates. Each vehicle runs in its own worker and publishes the Phase 5 payload to `vehicles/{vehicle_code}/gps`.

Defaults are a two-second publish interval and a speed range of 15–45 km/h. Override them with `GPS_SIMULATOR_PUBLISH_INTERVAL_SECONDS`, `GPS_SIMULATOR_MIN_SPEED_KMH`, and `GPS_SIMULATOR_MAX_SPEED_KMH`. To run only selected vehicles, set `GPS_SIMULATOR_VEHICLES=BUS-001,BUS-002`. Database read failures are retried with a capped backoff; Paho automatically retries MQTT connections.

Run locally after applying migrations and seeding assigned routes:

```powershell
python -m scripts.gps_simulator
```

For Docker, the simulator Compose service is opt-in. It reuses `.env` database credentials while overriding the database host to the internal `mysql` service and the broker host to `mosquitto`. Compose waits for MySQL's health check, and the simulator also retries database errors:

```powershell
docker compose --profile simulator up --build -d gps-simulator
docker compose --profile simulator logs -f gps-simulator
```

Stop it with `docker compose --profile simulator stop gps-simulator` or stop the whole Compose project with `docker compose down`.

## Run FastAPI locally

With the virtual environment activated and Docker services running:

```powershell
uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`. Interactive API documentation is at `http://127.0.0.1:8000/docs`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Basic application status |
| GET | `/health` | Checks actual MySQL connectivity with `SELECT 1`; responds with HTTP 503 if unavailable |
| POST | `/api/v1/auth/login` | Verify demo-user credentials and return an access token |
| GET | `/api/v1/auth/me` | Return the authenticated user's safe profile (Bearer token required) |
| GET | `/api/v1/me/route` | Return only the authenticated user's assigned route and ordered points |
| GET | `/api/v1/me/vehicle` | Return only the authenticated user's assigned vehicle |
| GET | `/api/v1/vehicles/{vehicle_id}` | Return a vehicle only when it belongs to the authenticated user |
| POST | `/api/v1/gps` | Ingest a GPS event using `X-API-Key` authentication |
| GET | `/api/v1/me/vehicle/location` | Return the assigned vehicle's latest location and computed status |
| GET | `/api/v1/me/vehicle/history` | Return paginated history for the assigned vehicle |

Test the endpoints from PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/
Invoke-RestMethod http://127.0.0.1:8000/health
```

Successful health response:

```json
{"status":"healthy","database":"connected"}
```

### Test authentication

Run the automated authentication, assignment, GPS, REST, MQTT, and simulator suite against an isolated in-memory SQLite database. It does not use or modify the development MySQL database:

```powershell
python -m pytest -q
```

In Swagger, open `http://127.0.0.1:8000/docs`, call `POST /api/v1/auth/login` with a seeded user's email and the local `SEED_DEMO_PASSWORD` value, then use **Authorize** and enter `Bearer <access_token>` before calling `GET /api/v1/auth/me`. The login JSON shape is `{"email":"user1@example.com","password":"<SEED_DEMO_PASSWORD>"}`. In Postman, send the same login JSON, copy `access_token`, then select **Bearer Token** authorization for the `/me` request.

In PowerShell, load the API key without printing it and submit a timestamped update:

```powershell
$apiKey = (Get-Content .env | Where-Object { $_ -match '^GPS_INGEST_API_KEY=' }) -replace '^GPS_INGEST_API_KEY=', ''
$timestamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$gpsBody = @{
  vehicle_id = "BUS-001"
  lat = 13.0827
  lng = 80.2707
  speed = 40.5
  timestamp = $timestamp
} | ConvertTo-Json

Invoke-RestMethod `
  -Uri http://127.0.0.1:8000/api/v1/gps `
  -Method Post `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $gpsBody
```

To publish to MQTT when Docker Compose is running, create a current UTC payload and publish to the broker from its Compose network:

```powershell
$timestamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$payload = "{`"vehicle_id`":`"BUS-001`",`"lat`":13.0827,`"lng`":80.2707,`"speed`":40.5,`"timestamp`":`"$timestamp`"}"
docker run --rm --network gps-tracker-api_default eclipse-mosquitto:2 `
  mosquitto_pub -h mosquitto -t vehicles/BUS-001/gps -m $payload
```

To watch five simulator messages in another PowerShell window:

```powershell
docker run --rm --network gps-tracker-api_default eclipse-mosquitto:2 `
  mosquitto_sub -h mosquitto -t "vehicles/+/gps" -v -C 5
```

If running the simulator locally instead of through Compose, use the local broker host from `.env` (`127.0.0.1`). Inspect simulator errors with `docker compose --profile simulator logs -f gps-simulator`; a missing-table error means migrations and seed data must be applied to the configured database first.

After logging in and setting `$headers` to the Bearer token, test assigned location and history:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/me/vehicle/location -Headers $headers
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/me/vehicle/history?limit=100&offset=0" -Headers $headers
```

The history endpoint accepts ISO timestamps with a timezone, for example `?from=2026-12-01T10:00:00Z&to=2026-12-01T11:00:00Z`. `from` later than `to`, timezone-naive values, and limits above 1000 return HTTP 422.

Unknown emails and incorrect passwords both return HTTP 401 with the same message. A correct password for an inactive account returns HTTP 403. Missing, invalid, or expired tokens return HTTP 401 with `WWW-Authenticate: Bearer`.

The `/me` endpoints derive ownership only from the verified JWT's database user. Supplying another `user_id`, `route_id`, or `vehicle_id` as query parameters does not change the result. The ID-based vehicle endpoint returns HTTP 403 when a vehicle belongs to a different user, and HTTP 404 when it does not exist. Users without assignments receive HTTP 404.

The REST ingest endpoint uses a separate `GPS_INGEST_API_KEY`, not a user JWT. A new accepted message returns HTTP 202; an unknown vehicle returns 404; a missing/incorrect key returns 401; invalid coordinates, speed, or timestamp return 422. Repeating an identical event returns `history_inserted: false`.

The current-location status is calculated dynamically: a location no older than `GPS_ONLINE_THRESHOLD_SECONDS` is online; older or absent locations are offline. History queries are restricted by the authenticated user's assignment, accept optional timezone-aware `from`/`to`, and use SQL filtering, timestamp ordering, and `limit`/`offset` pagination.

## Scope

Registration, refresh tokens, logout/revocation, live WebSockets, analytics, notifications, and route-deviation detection are not implemented.

## Known limitations

- Docker Compose starts MySQL and Mosquitto, plus the optional simulator; FastAPI is started separately with Uvicorn.
- Anonymous MQTT access is enabled only for local development. Production needs broker authentication, topic ACLs, TLS, and managed secrets.
- GPS REST ingestion uses one shared API key rather than individual device credentials. Protect and rotate it like a secret.
- Access tokens are stateless; logout, refresh tokens, and token revocation are not implemented.
- The default automated suite uses in-memory SQLite. MySQL and broker integration checks require separate test resources and should never target a database containing real user data.
