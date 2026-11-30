from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utc_now


class VehicleLatestLocation(Base):
    __tablename__ = "vehicle_latest_location"
    __table_args__ = (
        CheckConstraint("lat >= -90 AND lat <= 90", name="ck_latest_location_latitude"),
        CheckConstraint("lng >= -180 AND lng <= 180", name="ck_latest_location_longitude"),
    )

    vehicle_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("vehicles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    lat: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    lng: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    speed: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    ts: Mapped[datetime] = mapped_column(DATETIME(fsp=3), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    vehicle: Mapped[Vehicle] = relationship(back_populates="latest_location")


class GPSHistory(Base):
    __tablename__ = "gps_history"
    __table_args__ = (
        CheckConstraint("lat >= -90 AND lat <= 90", name="ck_gps_history_latitude"),
        CheckConstraint("lng >= -180 AND lng <= 180", name="ck_gps_history_longitude"),
        Index("ix_gps_history_vehicle_ts", "vehicle_id", "ts"),
        UniqueConstraint(
            "idempotency_key",
            name="uq_gps_history_idempotency_key",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("vehicles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    lat: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    lng: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    speed: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    ts: Mapped[datetime] = mapped_column(DATETIME(fsp=3), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)

    vehicle: Mapped[Vehicle] = relationship(back_populates="gps_history")
