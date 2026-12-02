import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.auth import router as auth_router
from app.api.v1.gps import router as gps_router
from app.api.v1.me import router as me_router
from app.api.v1.routes import router as routes_router
from app.api.v1.vehicles import router as vehicles_router
from app.core.config import settings
from app.db.session import engine
from app.mqtt.subscriber import MQTTGPSSubscriber

logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    logger.info(
        "Starting %s in %s mode",
        settings.app_name,
        settings.app_env,
    )
    subscriber = MQTTGPSSubscriber()
    application.state.mqtt_subscriber = subscriber
    await asyncio.to_thread(subscriber.start)
    try:
        yield
    finally:
        await asyncio.to_thread(subscriber.stop)
        engine.dispose()
        logger.info("Application shutdown complete")


app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan,
    debug=settings.debug,
    docs_url="/docs" if settings.api_docs_enabled else None,
    redoc_url="/redoc" if settings.api_docs_enabled else None,
    openapi_url="/openapi.json" if settings.api_docs_enabled else None,
)
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    )

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(gps_router)
api_router.include_router(me_router)
api_router.include_router(routes_router)
api_router.include_router(vehicles_router)
app.include_router(api_router)


@app.middleware("http")
async def log_api_errors(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "Unhandled API error method=%s path=%s",
            request.method,
            request.url.path,
        )
        raise

    if response.status_code >= 500:
        logger.error(
            "API request failed method=%s path=%s status=%s",
            request.method,
            request.url.path,
            response.status_code,
        )
    elif response.status_code >= 400:
        logger.warning(
            "API request rejected method=%s path=%s status=%s",
            request.method,
            request.url.path,
            response.status_code,
        )
    return response


@app.get("/")
def root() -> dict[str, str]:
    return {"message": settings.app_name, "status": "running"}


@app.get("/health/live")
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/health/ready")
@app.get("/health")
def readiness(request: Request, response: Response) -> dict[str, str]:
    database_connected = False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        database_connected = True
    except SQLAlchemyError as error:
        logger.warning(
            "Database readiness check failed (%s)",
            type(error).__name__,
        )

    subscriber = getattr(request.app.state, "mqtt_subscriber", None)
    try:
        mqtt_connected = (
            subscriber is not None
            and callable(getattr(subscriber, "is_connected", None))
            and subscriber.is_connected()
        )
    except Exception:
        logger.exception("Could not check MQTT subscriber readiness")
        mqtt_connected = False

    healthy = database_connected and mqtt_connected
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "healthy" if healthy else "unhealthy",
        "database": "connected" if database_connected else "disconnected",
        "mqtt": "connected" if mqtt_connected else "disconnected",
    }
