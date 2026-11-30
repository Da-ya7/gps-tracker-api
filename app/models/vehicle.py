from __future__ import annotations

from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        UniqueConstraint("code", name="uq_vehicles_code"),
        UniqueConstraint("plate", name="uq_vehicles_plate"),
        UniqueConstraint("mqtt_id", name="uq_vehicles_mqtt_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    plate: Mapped[str] = mapped_column(String(30), nullable=False)
    mqtt_id: Mapped[str] = mapped_column(String(100), nullable=False)

    assignment: Mapped[Assignment | None] = relationship(
        back_populates="vehicle",
        cascade="all, delete-orphan",
        single_parent=True,
    )
    latest_location: Mapped[VehicleLatestLocation | None] = relationship(
        back_populates="vehicle",
        cascade="all, delete-orphan",
        single_parent=True,
        passive_deletes=True,
    )
    gps_history: Mapped[list[GPSHistory]] = relationship(
        back_populates="vehicle",
        passive_deletes="all",
    )
