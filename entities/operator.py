from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, JSON, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base


class Operator(Base):
    __tablename__ = "operators"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    operator_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    department: Mapped[str | None] = mapped_column(String(100))
    company_name: Mapped[str | None] = mapped_column(String(200))
    driver_id: Mapped[int | None] = mapped_column(ForeignKey("drivers.id", ondelete="SET NULL"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    driver: Mapped["Driver | None"] = relationship()
    orders: Mapped[list["OperatorOrder"]] = relationship(back_populates="operator")


class OperatorOrder(Base):
    __tablename__ = "operator_orders"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    operator_id: Mapped[int] = mapped_column(ForeignKey("operators.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_code: Mapped[str | None] = mapped_column(String(64))
    product_id: Mapped[int | None] = mapped_column(Integer)
    preset_amount: Mapped[object | None] = mapped_column(Numeric(18, 6))
    total_amount: Mapped[object | None] = mapped_column(Numeric(18, 6))
    available_amount: Mapped[object | None] = mapped_column(Numeric(18, 6))
    currency: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    operator: Mapped["Operator"] = relationship(back_populates="orders")


class Record(Base):
    __tablename__ = "record"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    operator_id: Mapped[int] = mapped_column(ForeignKey("operators.id", ondelete="RESTRICT"), nullable=False)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("operator_orders.id", ondelete="SET NULL"), nullable=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    operator_code: Mapped[str] = mapped_column(String(64), nullable=False)
    operator_name: Mapped[str] = mapped_column(String(150), nullable=False)
    sale_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)
    finish_time: Mapped[object | None] = mapped_column(DateTime(timezone=True), nullable=True)
    gross_quantity: Mapped[object] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    net_quantity: Mapped[object] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    raw_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    recorded_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
