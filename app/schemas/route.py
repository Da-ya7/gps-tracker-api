from pydantic import BaseModel, ConfigDict, Field


class RoutePointResponse(BaseModel):
    seq: int
    lat: float
    lng: float

    model_config = ConfigDict(from_attributes=True)


class RouteResponse(BaseModel):
    id: int
    name: str
    description: str | None
    start_name: str
    end_name: str
    points: list[RoutePointResponse] = Field(validation_alias="route_points")

    model_config = ConfigDict(from_attributes=True)


class RouteCatalogItem(BaseModel):
    id: int
    name: str
    description: str | None
    start_name: str
    end_name: str
    point_count: int
    vehicle_count: int
