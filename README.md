# GPS Vehicle Tracking API

Phase 1 establishes the backend foundation for a GPS-based vehicle tracking system. It provides centralized configuration, a SQLAlchemy database connection, a FastAPI application with a database health check, and local MySQL and MQTT services. It does not yet include business models, authentication, tracking APIs, or an MQTT subscriber.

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
  models/              Reserved for later-phase models
  schemas/             Reserved for request and response schemas
  repositories/        Reserved for data access logic
  services/            Reserved for business logic
  api/v1/              Reserved for versioned API routes
  mqtt/                Reserved for MQTT integration
  main.py              FastAPI app, root endpoint, and database health check
mosquitto/              Local broker configuration
```

The health endpoint runs `SELECT 1` using the shared SQLAlchemy engine. The engine enables `pool_pre_ping` to detect stale pooled connections and recycles connections after 30 minutes.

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

Compose reads `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, and `MYSQL_ROOT_PASSWORD` from `.env`. The application connects through `DATABASE_URL`, by default:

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
