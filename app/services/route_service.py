from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.repositories.routes_repository import get_route_catalog_rows


@dataclass(frozen=True)
class RouteCatalogEntry:
    id: int
    name: str
    description: str | None
    start_name: str
    end_name: str
    point_count: int
    vehicle_count: int


def get_route_catalog(session: Session) -> list[RouteCatalogEntry]:
    return [
        RouteCatalogEntry(
            id=route.id,
            name=route.name,
            description=route.description,
            start_name=route.start_name,
            end_name=route.end_name,
            point_count=point_count,
            vehicle_count=vehicle_count,
        )
        for route, point_count, vehicle_count in get_route_catalog_rows(session)
    ]
