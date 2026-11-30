from __future__ import annotations

from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Integer, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class RoutePoint(Base):
    __tablename__ = "route_points"
    __table_args__ = (
        UniqueConstraint("route_id", "seq", name="uq_route_points_route_seq"),
        CheckConstraint("lat >= -90 AND lat <= 90", name="ck_route_points_latitude"),
        CheckConstraint("lng >= -180 AND lng <= 180", name="ck_route_points_longitude"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    route_id: Mapped[int] = mapped_column(
        ForeignKey("routes.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    lat: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    lng: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)

    route: Mapped[Route] = relationship(back_populates="route_points")
