from pydantic import BaseModel, ConfigDict


class VehicleResponse(BaseModel):
    id: int
    code: str
    plate: str

    model_config = ConfigDict(from_attributes=True)
