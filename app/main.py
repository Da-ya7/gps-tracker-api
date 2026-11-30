import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.auth import router as auth_router
from app.api.v1.gps import router as gps_router
from app.api.v1.me import router as me_router
from app.api.v1.vehicles import router as vehicles_router
from app.core.config import settings
from app.db.session import engine
from app.mqtt.subscriber import MQTTGPSSubscriber

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    subscriber = MQTTGPSSubscriber()
    application.state.mqtt_subscriber = subscriber
    await asyncio.to_thread(subscriber.start)
    try:
        yield
    finally:
        await asyncio.to_thread(subscriber.stop)


app = FastAPI(title=settings.app_name, lifespan=lifespan)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(gps_router)
api_router.include_router(me_router)
api_router.include_router(vehicles_router)
app.include_router(api_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"message": settings.app_name, "status": "running"}


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.warning("Database health check failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unhealthy", "database": "disconnected"}

    return {"status": "healthy", "database": "connected"}
