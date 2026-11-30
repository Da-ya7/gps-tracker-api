import logging

from fastapi import APIRouter, FastAPI, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.auth import router as auth_router
from app.api.v1.me import router as me_router
from app.api.v1.vehicles import router as vehicles_router
from app.core.config import settings
from app.db.session import engine

logger = logging.getLogger(__name__)

app = FastAPI(title=settings.app_name)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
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
