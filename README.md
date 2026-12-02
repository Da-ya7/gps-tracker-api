# GPS Vehicle Tracking API

This project includes the backend foundation, database schema, JWT authentication, self-signup with route selection, assignment-scoped APIs, and GPS tracking. GPS updates can arrive through MQTT or an API-key-protected REST endpoint. The backend stores history, atomically maintains each vehicle's latest location, and exposes assignment-scoped current and historical tracking.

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
  main.py              FastAPI app, lifecycle, logging, and health endpoints
alembic/                Migration environment and versioned schema changes
scripts/seed.py         Idempotent development data setup
scripts/gps_simulator.py Simulates assigned vehicles and publishes route GPS
mosquitto/              Local broker configuration
```

The readiness endpoint checks MySQL with `SELECT 1` and verifies the MQTT subscriber is connected. The liveness endpoint checks only that the API process responds. The shared SQLAlchemy engine enables `pool_pre_ping` to detect stale pooled connections and recycles connections after 30 minutes.

## Database schema and migrations

The seven application tables are `users`, `routes`, `route_points`, `vehicles`, `assignments`, `vehicle_latest_location`, and `gps_history`. Uniqueness, foreign keys, coordinate range checks, and the `(vehicle_id, ts)` history index are enforced in the database. Each user can have at most one assignment; a vehicle belongs to a route and can be shared by multiple users. A route can have many points and many vehicles.

Phase 5 adds a nullable unique `idempotency_key` to `gps_history`. New messages use a SHA-256 key derived from vehicle, normalized timestamp, coordinates, and speed. This lets MySQL reject duplicate deliveries atomically while allowing pre-existing rows to remain null. Identical observations with the same stored timestamp/coordinates/speed are treated as the same event. GPS history still keeps distinct valid timestamps, including out-of-order arrivals.

The route/vehicle migration backfills `vehicles.route_id` from existing assignments, adds a regular index to `assignments.vehicle_id` before dropping its unique index (required by MySQL's foreign-key index rules), and lowercases existing user emails where doing so does not collide. Any emails skipped due to case-insensitive collisions are reported by the migration. Test and apply this revision against MySQL 8; SQLite tests do not verify MySQL index/FK behavior. Downgrading is refused while a vehicle is shared, because the previous schema required one assignment per vehicle.

Apply the migrations before running the upgraded API:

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
pip install -r requirements-dev.txt
```

The repository's `.env` contains local-only development values and is ignored by Git. To set up another environment, copy `.env.example` to `.env` and replace the placeholder values. Keep real credentials out of source control.

The production template is `.env.production.example`. Copy it to the ignored `.env.production`, replace every placeholder, and provide the certificate/password files it references. Production mode fails startup if required secrets, TLS, database credentials, or CORS origins are invalid. Do not copy the development `.env` into production.

Set `SECRET_KEY` and `GPS_INGEST_API_KEY` to separate cryptographically random values of at least 32 characters before starting the API. Set `SEED_DEMO_PASSWORD` to a unique local password before creating demo users. `ALGORITHM` is restricted to `HS256`; access tokens last no more than 60 minutes. Never reuse database credentials as either key.

| Variable | Purpose |
|---|---|
| `APP_NAME`, `APP_ENV` | API title and `development`, `test`, or `production` mode |
| `DEBUG`, `LOG_LEVEL` | Debug responses and application log verbosity; production rejects debug mode |
| `CORS_ALLOWED_ORIGINS` | Comma-separated browser origins; production requires explicit HTTPS origins |
| `DATABASE_URL` | SQLAlchemy database connection, including credentials |
| `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD`, `MYSQL_PORT` | MySQL container setup; use development-only values locally |
| `DATABASE_HOST_OVERRIDE`, `DATABASE_PORT_OVERRIDE` | Optional SQLAlchemy URL overrides; Compose sets these for container networking |
| `SECRET_KEY`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT signing configuration; algorithm is restricted to HS256 |
| `SEED_DEMO_PASSWORD` | Local seed-account password; required only when the seed script creates users |
| `MQTT_BROKER_HOST`, `MQTT_BROKER_PORT`, `MQTT_USERNAME`, `MQTT_PASSWORD` | MQTT address and credentials; required in production |
| `MQTT_TLS_CA_CERT` | CA certificate path for verifying the MQTT broker's TLS certificate |
| `GPS_INGEST_API_KEY` | Separate API key for REST GPS ingestion |
| `GPS_ONLINE_THRESHOLD_SECONDS` | Age limit for reporting a latest location as online |
| `ROUTE_OFF_ROUTE_THRESHOLD_M` | Distance threshold for route deviation; defaults to 150 m |
| `ROUTE_ARRIVAL_THRESHOLD_KM` | Remaining route distance used to mark arrival; defaults to 0.1 km |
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

The simulator reads vehicle assignments and their route points from MySQL, orders points by `route_points.seq`, and skips vehicles whose assigned route has fewer than two usable points. The demo routes seeded by `python -m scripts.seed` are based in Chennai: Route A runs from Dr. Kamakshi Memorial Hospital in Pallikaranai to IIT Madras Research Park in Tharamani, and Route B runs from Chennai Central to Guindy National Park. Rerun the seed command to update these demo routes in an existing database. The simulator interpolates along route segments using elapsed time and a configurable speed in km/h; it does not invent coordinates. Each vehicle runs in its own worker and publishes the Phase 5 payload to `vehicles/{vehicle_code}/gps`.

Defaults are a two-second publish interval and a speed range of 15–45 km/h. Override them with `GPS_SIMULATOR_PUBLISH_INTERVAL_SECONDS`, `GPS_SIMULATOR_MIN_SPEED_KMH`, and `GPS_SIMULATOR_MAX_SPEED_KMH`. To run only selected vehicles, set `GPS_SIMULATOR_VEHICLES=BUS-001,BUS-002`. Database read failures are retried with a capped backoff; Paho automatically retries MQTT connections.

The simulator shuts down cleanly on Ctrl+C and Docker's SIGTERM signal, stopping its worker threads and MQTT client before disposing the database engine. Successful per-vehicle GPS logs omit coordinates.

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
| GET | `/health/live` | API process liveness; does not depend on MySQL or MQTT |
| GET | `/health`, `/health/ready` | Readiness; checks MySQL and MQTT and responds HTTP 503 if either is unavailable |
| POST | `/api/v1/auth/login` | Verify demo-user credentials and return an access token |
| POST | `/api/v1/auth/register` | Create an active account and return an access token |
| GET | `/api/v1/auth/me` | Return the authenticated user's safe profile (Bearer token required) |
| GET | `/api/v1/routes` | Authenticated route picker catalog; no coordinates or user data |
| POST | `/api/v1/me/assignment` | Assign the authenticated user to a route and its least-loaded vehicle |
| GET | `/api/v1/me/route` | Return only the authenticated user's assigned route and ordered points |
| GET | `/api/v1/me/vehicle` | Return only the authenticated user's assigned vehicle |
| GET | `/api/v1/vehicles/{vehicle_id}` | Return a vehicle only when it belongs to the authenticated user |
| POST | `/api/v1/gps` | Ingest a GPS event using `X-API-Key` authentication |
| GET | `/api/v1/me/vehicle/location` | Return the assigned vehicle's latest location, status, and nullable route progress/ETA |
| GET | `/api/v1/me/vehicle/history` | Return paginated history for the assigned vehicle |

### Signup and route selection

1. Register with `POST /api/v1/auth/register`; the response is the same bearer token shape as login. A new user has no assignment yet.
2. Send the returned token to `GET /api/v1/routes` and let the user choose a route.
3. Submit the route ID to `POST /api/v1/me/assignment`. The API assigns a vehicle on that route with the fewest current users, breaking ties by vehicle ID.
4. Use the existing `/api/v1/me/vehicle`, `/api/v1/me/route`, and location/history endpoints. They continue to derive the assignment only from the authenticated user's token.

Registration request:

```json
{"name":"Sam Driver","email":"sam@example.com","password":"a-long-password"}
```

Registration response:

```json
{"access_token":"<access-token>","token_type":"bearer"}
```

Route catalog response:

```json
[
  {
    "id": 1,
    "name": "Route A",
    "description": "Hospital to research park",
    "start_name": "Hospital",
    "end_name": "Research Park",
    "point_count": 3,
    "vehicle_count": 2
  }
]
```

Assignment request and response:

```json
{"route_id":1}
```

```json
{
  "route": {
    "id": 1,
    "name": "Route A",
    "description": "Hospital to research park",
    "start_name": "Hospital",
    "end_name": "Research Park",
    "points": [{"seq":1,"lat":12.949024,"lng":80.209334}]
  },
  "vehicle": {"id":1,"code":"BUS-001","plate":"DEMO-001"}
}
```

Test the endpoints from PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/
Invoke-RestMethod http://127.0.0.1:8000/health
```

Successful health response:

```json
{"status":"healthy","database":"connected","mqtt":"connected"}
```

The liveness endpoint returns `{"status":"alive"}` even while a dependency is down. Production disables `/docs`, `/redoc`, and `/openapi.json`.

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

### Route progress and ETA

The assigned vehicle's location response includes `route_progress` when its latest location is online and the assigned route has at least two points; otherwise it is `null`. Progress follows the route's ordered point polyline, projecting the GPS position onto its nearest segment. It is an estimate based on straight-line segments, not road-snapped navigation. Off-route status uses `ROUTE_OFF_ROUTE_THRESHOLD_M` (default 150 m), and arrival uses `ROUTE_ARRIVAL_THRESHOLD_KM` (default 0.1 km). ETA uses the average of up to 10 usable GPS speeds from the last five minutes, falling back to the latest speed; ETA is omitted when speed is unavailable or the vehicle is off route.

```json
{
  "vehicle_id": "BUS-001",
  "latitude": 13.05,
  "longitude": 80.25,
  "speed": 28.4,
  "timestamp": "2026-12-02T06:32:24Z",
  "status": "online",
  "route_progress": {
    "percent": 62.4,
    "distance_total_km": 14.82,
    "distance_travelled_km": 9.25,
    "distance_remaining_km": 5.57,
    "avg_speed_kmh": 28.4,
    "eta_seconds": 706,
    "eta_at": "2026-12-02T06:44:10Z",
    "off_route": false,
    "distance_from_route_m": 18.2,
    "arrived": false
  }
}
```

## Production deployment preparation

This repository contains a production Compose template; it has not been deployed to a hosting provider. A production rollout still needs a real DNS name, an HTTPS reverse proxy or managed ingress, production secrets, TLS certificates, and an approved process to provision users and assignments. Do not treat the development Compose file or the demo seed script as production deployment instructions.

### Suggested host and network

- Start with a supported Linux server, at least 2 vCPUs and 4 GB RAM, SSD-backed storage, Docker Engine, and the Docker Compose plugin. Size MySQL storage and CPU for actual GPS message volume and retention requirements; these are starting suggestions, not a capacity guarantee.
- Put the API behind an HTTPS reverse proxy or managed ingress. Production Compose binds the API to `127.0.0.1` on the host; it is not exposed as public plain HTTP.
- Production MQTT listens on TLS port `8883`. The TLS server certificate must include `mosquitto` in its Subject Alternative Names for the internal health check, as well as the public broker DNS name used by devices.
- MySQL is not published to a host port. Use the `gps_user` application account, not the MySQL root account, for application queries.

### Production environment and secrets

Copy the safe template, then inject real values from a secrets manager or a securely permissioned deployment environment:

```powershell
Copy-Item .env.production.example .env.production
```

Set separate cryptographically random `SECRET_KEY` and `GPS_INGEST_API_KEY` values (at least 32 characters), a unique MySQL application password and root password, and a strong MQTT password. `DATABASE_URL` must use the same MySQL username/password/database as `MYSQL_USER`, `MYSQL_PASSWORD`, and `MYSQL_DATABASE`; URL-encode reserved characters in the URL password. `CORS_ALLOWED_ORIGINS` must contain the exact HTTPS frontend origins, separated by commas. Never use wildcard origins.

The MQTT password file, CA certificate, TLS server certificate, and private key are external files referenced by `.env.production`. Create the password file interactively so the password is not placed in command arguments:

```powershell
New-Item -ItemType Directory -Force .\secrets | Out-Null
$secretDirectory = (Resolve-Path .\secrets).Path
docker run --rm -it --mount "type=bind,source=$secretDirectory,target=/secrets" eclipse-mosquitto:2 mosquitto_passwd -c /secrets/mosquitto.passwd gps_backend
```

Enter the same strong MQTT password used as `MQTT_PASSWORD` in `.env.production`. The Mosquitto password file must contain the `gps_backend` user; `mosquitto/acl.prod` grants that service identity access to GPS topics and the broker health topic. Keep the private key and password file readable by the Mosquitto container but not world-readable on the host. The Compose secrets are mounted read-only into the relevant containers.

`MQTT_USERNAME` / `MQTT_PASSWORD` are service credentials shared by the API subscriber and simulator. This is stronger than anonymous MQTT, but it is not per-vehicle identity. A shared `GPS_INGEST_API_KEY` is also not sufficient authentication for production GPS devices. Use a device identity and credential design, rotation/revocation, and rate limiting before onboarding real vehicles.

### Build, migrate, and start production services

Run these commands only after `.env.production` and the referenced secret/certificate files are in place:

```powershell
docker compose --env-file .env.production -f docker-compose.prod.yml config --quiet
docker compose --env-file .env.production -f docker-compose.prod.yml build api
docker compose --env-file .env.production -f docker-compose.prod.yml up -d mysql mosquitto
docker compose --env-file .env.production -f docker-compose.prod.yml run --rm api alembic upgrade head
docker compose --env-file .env.production -f docker-compose.prod.yml up -d api
```

The first command validates Compose interpolation and YAML; it does not prove that the credentials or certificates work. The MySQL health check rejects the template root-password placeholder and requires a long, varied password before reporting healthy. Mosquitto checks authenticated TLS publishing. API startup waits for both services to be healthy, and `/health/ready` remains unhealthy until both dependencies connect. Migrations are a deliberate one-off operation; they are not automatically run by the API container. Do not run `python -m scripts.seed` in production: it creates demo data, and this repository does not yet include a secure production user/assignment provisioning command.

To run the simulator as an optional production container:

```powershell
docker compose --env-file .env.production -f docker-compose.prod.yml --profile simulator up -d gps-simulator
```

The API container uses one Uvicorn worker because the MQTT subscriber currently uses a fixed client ID; scaling API replicas requires revisiting subscriber identity and message fan-out first.

### Health, logs, restart, and updates

```powershell
docker compose --env-file .env.production -f docker-compose.prod.yml ps
Invoke-RestMethod http://127.0.0.1:8000/health/live
Invoke-RestMethod http://127.0.0.1:8000/health/ready
docker compose --env-file .env.production -f docker-compose.prod.yml logs --tail 200 api mysql mosquitto
docker compose --env-file .env.production -f docker-compose.prod.yml restart api
```

Liveness should return `{"status":"alive"}`. Readiness should return HTTP 200 with both database and MQTT connected; otherwise it returns HTTP 503 and identifies which dependency is unavailable. Logs go to container stdout/stderr. Do not enable SQL echo or log request headers/bodies in production.

Before an update, take and verify a backup, build/tag the new image, review migrations, and apply them once before replacing the API container. The named database and broker volumes are persistent. `docker compose down` preserves them; **do not use `docker compose down -v` on production data**. Keep the prior image tag and a tested backup for rollback.

### Migration status and database backup/restore

```powershell
docker compose --env-file .env.production -f docker-compose.prod.yml run --rm api alembic current
docker compose --env-file .env.production -f docker-compose.prod.yml run --rm api alembic history
```

Create a timestamped backup using MySQL's consistent InnoDB snapshot option. The dump is copied to the ignored `backups` folder; protect it as sensitive production data and encrypt it at rest and in transit:

```powershell
$backupDirectory = Join-Path (Get-Location) "backups"
New-Item -ItemType Directory -Force $backupDirectory | Out-Null
$backupFile = Join-Path $backupDirectory ("gps_tracker_{0}.sql" -f (Get-Date -Format "yyyyMMdd_HHmmss"))
docker compose --env-file .env.production -f docker-compose.prod.yml exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysqldump --single-transaction --routines --triggers --no-tablespaces -uroot "$MYSQL_DATABASE" > /tmp/gps_tracker_backup.sql'
if ($LASTEXITCODE -ne 0) { throw "MySQL backup failed" }
docker compose --env-file .env.production -f docker-compose.prod.yml cp mysql:/tmp/gps_tracker_backup.sql $backupFile
if ($LASTEXITCODE -ne 0) { throw "Copying the MySQL backup failed" }
```

Restore into a **new, empty recovery database**, not over the live database. Choose a unique recovery name and verify its tables and data before planning a controlled recovery:

```powershell
$backupFile = "D:\secure-backups\gps_tracker_YYYYMMDD_HHMMSS.sql"
docker compose --env-file .env.production -f docker-compose.prod.yml cp $backupFile mysql:/tmp/gps_tracker_restore.sql
if ($LASTEXITCODE -ne 0) { throw "Copying the backup into MySQL failed" }
docker compose --env-file .env.production -f docker-compose.prod.yml exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "CREATE DATABASE gps_tracker_recovery_20261201 CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"'
if ($LASTEXITCODE -ne 0) { throw "Creating the recovery database failed; choose a new empty name" }
docker compose --env-file .env.production -f docker-compose.prod.yml exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot gps_tracker_recovery_20261201 < /tmp/gps_tracker_restore.sql'
if ($LASTEXITCODE -ne 0) { throw "Restoring the backup failed" }
docker compose --env-file .env.production -f docker-compose.prod.yml exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "SHOW TABLES FROM gps_tracker_recovery_20261201"'
```

The recovery command creates a new database and does not drop or overwrite an existing one. Practice backup and restore on a disposable test instance, and verify that the dump is readable before relying on it.

## Scope

Registration, refresh tokens, logout/revocation, live WebSockets, analytics, notifications, and route-deviation detection are not implemented.

## Known limitations

- The default development Compose file starts MySQL and Mosquitto, plus the optional simulator; FastAPI is started separately with Uvicorn. A production template is provided separately, but has not been deployed.
- The production template expects externally provided secrets and certificates, and the host still needs an HTTPS ingress/reverse proxy.
- GPS REST ingestion uses one shared API key rather than individual device credentials. Protect and rotate it like a secret.
- MQTT API and simulator use a shared service identity; individual vehicle credentials and per-device revocation are not implemented.
- Access tokens are stateless; logout, refresh tokens, and token revocation are not implemented.
- There is no secure production user/assignment provisioning workflow. The seed script is for development only.
- The default automated suite uses in-memory SQLite. MySQL, TLS certificate, broker restart, backup/restore, and hosting-provider checks require separate test resources and were not all exercised here.
