from __future__ import annotations

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Route(Base):
    __tablename__ = "routes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    start_name: Mapped[str] = mapped_column(String(150), nullable=False)
    end_name: Mapped[str] = mapped_column(String(150), nullable=False)

    route_points: Mapped[list[RoutePoint]] = relationship(
        back_populates="route",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="RoutePoint.seq",
    )
    assignments: Mapped[list[Assignment]] = relationship(
        back_populates="route",
        passive_deletes="all",
    )
    vehicles: Mapped[list[Vehicle]] = relationship(
        back_populates="route",
        passive_deletes="all",
    )
