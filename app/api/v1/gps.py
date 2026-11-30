import hmac

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db
from app.schemas.gps import GPSData, GPSIngestionResponse
from app.services.gps_ingest_service import UnknownVehicleError, ingest_gps_data

router = APIRouter(prefix="/gps", tags=["GPS ingestion"])
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_gps_api_key(api_key: str | None = Depends(api_key_header)) -> None:
    expected_key = settings.gps_ingest_api_key.get_secret_value()
    if api_key is None or not hmac.compare_digest(
        api_key.encode("utf-8"),
        expected_key.encode("utf-8"),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing GPS ingestion API key",
        )


@router.post(
    "",
    response_model=GPSIngestionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_gps_api_key)],
)
def ingest_gps(
    data: GPSData,
    session: Session = Depends(get_db),
) -> GPSIngestionResponse:
    try:
        result = ingest_gps_data(session, data)
    except UnknownVehicleError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown vehicle code",
        ) from None

    return GPSIngestionResponse(
        vehicle_id=result.vehicle_id,
        history_inserted=result.history_inserted,
        latest_location_updated=result.latest_location_updated,
    )
