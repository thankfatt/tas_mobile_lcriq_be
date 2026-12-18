from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database.base import Base


class MeasurementSession(Base):
    __tablename__ = "measurement_sessions"
    __table_args__ = (
        Index("ix_measurement_sessions_status", "status"),
        CheckConstraint("status IN ('REGISTERED','IN_PROGRESS','COMPLETED','CANCELLED','REVIEW_REQUIRED')", name="ck_measurement_sessions_status"),
        CheckConstraint("capture_status IN ('NOT_CAPTURED','CAPTURING','CAPTURED','FAILED')", name="ck_measurement_sessions_capture_status"),
    )
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    session_code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    driver_id: Mapped[int] = mapped_column(ForeignKey("drivers.id", ondelete="RESTRICT"), nullable=False, index=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="RESTRICT"), nullable=False, index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="RESTRICT"), nullable=False, index=True)
    preset: Mapped[str | None] = mapped_column(String(80))
    target_quantity: Mapped[object | None] = mapped_column(Numeric(18, 6))
    target_quantity_unit: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="IN_PROGRESS")
    capture_status: Mapped[str] = mapped_column(String(20), nullable=False, default="NOT_CAPTURED", server_default="NOT_CAPTURED")
    # Registration flow: who booked the trip, and how far the bay operator got
    # with the device (NONE -> PRESET_LOADED -> STARTED -> ENDED).
    registered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    delivery_step: Mapped[str] = mapped_column(String(20), nullable=False, default="NONE", server_default="NONE")
    started_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[object | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    operator: Mapped["User"] = relationship(back_populates="sessions", foreign_keys=[operator_id])
    driver: Mapped["Driver"] = relationship(back_populates="sessions")
    vehicle: Mapped["Vehicle"] = relationship(back_populates="sessions")
    device: Mapped["Device"] = relationship(back_populates="sessions")
    snapshot: Mapped["MeasurementSnapshot | None"] = relationship(back_populates="session", uselist=False)
    notes: Mapped[list["MeasurementNote"]] = relationship(back_populates="session")


class MeasurementSnapshot(Base):
    __tablename__ = "measurement_snapshots"
    __table_args__ = (UniqueConstraint("session_id", name="uq_measurement_snapshots_session_id"),)
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("measurement_sessions.id", ondelete="RESTRICT"), nullable=False)
    gross_quantity: Mapped[object | None] = mapped_column(Numeric(18, 6))
    net_quantity: Mapped[object | None] = mapped_column(Numeric(18, 6))
    flow_rate: Mapped[object | None] = mapped_column(Numeric(18, 6))
    temperature: Mapped[object | None] = mapped_column(Numeric(10, 4))
    quantity_unit: Mapped[str | None] = mapped_column(String(50))
    temperature_unit: Mapped[str | None] = mapped_column(String(20))
    captured_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())
    session: Mapped[MeasurementSession] = relationship(back_populates="snapshot")


class MeasurementNote(Base):
    __tablename__ = "measurement_notes"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("measurement_sessions.id", ondelete="RESTRICT"), nullable=False, index=True)
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())
    session: Mapped[MeasurementSession] = relationship(back_populates="notes")
    operator: Mapped["User"] = relationship(back_populates="notes")
