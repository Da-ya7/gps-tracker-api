from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.schemas.route import RouteCatalogItem
from app.services.route_service import get_route_catalog

router = APIRouter(
    prefix="/routes",
    tags=["routes"],
    dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=list[RouteCatalogItem])
def list_routes(session: Session = Depends(get_db)) -> list[RouteCatalogItem]:
    return [
        RouteCatalogItem.model_validate(entry, from_attributes=True)
        for entry in get_route_catalog(session)
    ]
