from sqlalchemy import BigInteger, DateTime, FetchedValue, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base


class DriverHistory(Base):
    __tablename__ = "driver_history"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    driver_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rfid_epc: Mapped[str | None] = mapped_column(String(64))
    check_in_time: Mapped[object] = mapped_column(DateTime, nullable=False)
    check_out_time: Mapped[object | None] = mapped_column(DateTime)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, FetchedValue())
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="IN")
    note: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[object] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[object] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("idx_driver_id", "driver_id"),
        Index("idx_check_in_time", "check_in_time"),
        Index("idx_status", "status"),
    )
