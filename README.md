# GPS Vehicle Tracking API

This project currently includes the Phase 1 backend foundation, Phase 2 database schema, Phase 3 JWT authentication, and Phase 4 assignment-scoped route and vehicle reads. It provides centralized configuration, SQLAlchemy models, Alembic migrations, an idempotent development seed script, authenticated APIs, a FastAPI database health check, and local MySQL and MQTT services. It does not include registration, tracking APIs, or an MQTT subscriber.

## Technology stack

- Python 3.11+
- FastAPI and Uvicorn
- SQLAlchemy 2.0 and PyMySQL
- Alembic versioned database migrations
- Pydantic Settings
- PyJWT, Passlib/bcrypt, and Pydantic email validation
- MySQL 8.0
- Eclipse Mosquitto 2 and Paho MQTT (dependency only)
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
  repositories/        Assignment-scoped database queries
  services/            Authentication and assignment business rules
  api/v1/auth.py       Login and authenticated profile routes
  api/v1/me.py         Current user's assigned route and vehicle
  api/v1/vehicles.py   Ownership-checked vehicle lookup by ID
  mqtt/                Reserved for MQTT integration
  main.py              FastAPI app, root endpoint, and database health check
alembic/                Migration environment and versioned schema changes
scripts/seed.py         Idempotent development data setup
mosquitto/              Local broker configuration
```

The health endpoint runs `SELECT 1` using the shared SQLAlchemy engine. The engine enables `pool_pre_ping` to detect stale pooled connections and recycles connections after 30 minutes.

## Database schema and migrations

The seven application tables are `users`, `routes`, `route_points`, `vehicles`, `assignments`, `vehicle_latest_location`, and `gps_history`. Uniqueness, foreign keys, coordinate range checks, and the `(vehicle_id, ts)` history index are enforced in the database. Assignment relationships are one-to-one for users and vehicles; a route can have many points and many assignments.

After MySQL is running, apply committed migrations and seed the demo data:

```powershell
alembic upgrade head
python -m scripts.seed
```

The seed script uses `GpsDemo!2026` as a development-only password for the three demo users and stores bcrypt hashes, not plaintext passwords. Do not use this password outside local development.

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

Set `SECRET_KEY` to a cryptographically random value of at least 32 characters before starting the API. `ALGORITHM` is restricted to `HS256`, and `ACCESS_TOKEN_EXPIRE_MINUTES` defaults to 60. Never reuse database credentials as the JWT signing key.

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

The broker listens on `localhost:1883`. `MQTT_BROKER_HOST` and `MQTT_BROKER_PORT` configure the application's future MQTT connection. Anonymous access is enabled only to simplify local development. **Production must require authentication and configure topic ACLs.**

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

Run the automated authentication and assignment-authorization suite against an isolated in-memory SQLite database. It does not use or modify the development MySQL database:

```powershell
python -m pytest -q
```

In Swagger, open `http://127.0.0.1:8000/docs`, call `POST /api/v1/auth/login` with a seeded user's email and the Phase 2 development demo password, then use **Authorize** and enter `Bearer <access_token>` before calling `GET /api/v1/auth/me`. In Postman, send the same login JSON, copy `access_token`, then select **Bearer Token** authorization for the `/me` request.

Unknown emails and incorrect passwords both return HTTP 401 with the same message. A correct password for an inactive account returns HTTP 403. Missing, invalid, or expired tokens return HTTP 401 with `WWW-Authenticate: Bearer`.

The `/me` endpoints derive ownership only from the verified JWT's database user. Supplying another `user_id`, `route_id`, or `vehicle_id` as query parameters does not change the result. The ID-based vehicle endpoint returns HTTP 403 when a vehicle belongs to a different user, and HTTP 404 when it does not exist. Users without assignments receive HTTP 404.

## Scope

Registration, refresh tokens, logout/revocation, route and vehicle APIs, GPS ingestion, and MQTT subscription are not implemented.
