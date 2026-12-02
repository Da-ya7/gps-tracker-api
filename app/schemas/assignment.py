from pydantic import BaseModel, ConfigDict, Field

from app.schemas.route import RouteResponse
from app.schemas.vehicle import VehicleResponse


class RouteSelectionRequest(BaseModel):
    route_id: int = Field(gt=0)

    model_config = ConfigDict(extra="forbid")


class AssignmentResponse(BaseModel):
    route: RouteResponse
    vehicle: VehicleResponse
