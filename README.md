# GPS Vehicle Tracking API

This project currently includes Phase 1's backend foundation and Phase 2's database schema. It provides centralized configuration, SQLAlchemy models, Alembic migrations, an idempotent development seed script, a FastAPI database health check, and local MySQL and MQTT services. It does not include authentication APIs, tracking APIs, or an MQTT subscriber.

## Technology stack

- Python 3.11+
- FastAPI and Uvicorn
- SQLAlchemy 2.0 and PyMySQL
- Alembic (dependency included; no business migrations in this phase)
- Pydantic Settings
- MySQL 8.0
- Eclipse Mosquitto 2 and Paho MQTT (dependency only)
- Docker Compose

## Architecture

```text
app/
  core/config.py       Environment and .env configuration
  db/base.py           SQLAlchemy DeclarativeBase
  db/session.py        Shared engine and SessionLocal factory
  models/              User, route, route-point, vehicle, assignment, and GPS tables
  schemas/             Reserved for request and response schemas
  repositories/        Reserved for data access logic
  services/            Reserved for business logic
  api/v1/              Reserved for versioned API routes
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

Test the endpoints from PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/
Invoke-RestMethod http://127.0.0.1:8000/health
```

Successful health response:

```json
{"status":"healthy","database":"connected"}
```

## Scope

This is Phase 1 only. User authentication, business models, GPS data, MQTT subscription, and business APIs are intentionally deferred.
