"""Các model bất biến dùng làm kết quả của business service."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .constants import (
    DEL_CODE_BEGIN_DELIVERY,
    DEL_CODE_DELIVERY_ACTIVE,
    DEL_CODE_FLOW_ACTIVE,
    DEL_CODE_NEW_DELIVERY_QUEUED,
    DEL_CODE_TICKET_PENDING,
    DEL_CODE_TRANSACTION_SAVED,
    DEL_STATUS_END_REQUEST,
    DEL_STATUS_STOP_REQUEST,
)


@dataclass(frozen=True, slots=True)
class DeviceIdentity:
    product_id: int
    product_name: str


@dataclass(frozen=True, slots=True)
class DeviceVersion:
    major: int
    minor: int


@dataclass(frozen=True, slots=True)
class MachineStatus:
    return_code: int
    device_status: int
    printer_status: int
    delivery_status: int
    delivery_code: int

    @property
    def delivery(self) -> "DeliveryStatus":
        return DeliveryStatus(
            return_code=self.return_code,
            device_status=self.device_status,
            delivery_status=self.delivery_status,
            delivery_code=self.delivery_code,
        )


@dataclass(frozen=True, slots=True)
class DeliveryStatus:
    return_code: int
    device_status: int
    delivery_status: int
    delivery_code: int

    @property
    def flow_active(self) -> bool:
        return bool(self.delivery_code & DEL_CODE_FLOW_ACTIVE)

    @property
    def delivery_active(self) -> bool:
        return bool(self.delivery_code & DEL_CODE_DELIVERY_ACTIVE)

    @property
    def beginning(self) -> bool:
        return bool(self.delivery_code & DEL_CODE_BEGIN_DELIVERY)

    @property
    def queued(self) -> bool:
        return bool(self.delivery_code & DEL_CODE_NEW_DELIVERY_QUEUED)

    @property
    def ticket_pending(self) -> bool:
        return bool(self.delivery_code & DEL_CODE_TICKET_PENDING)

    @property
    def transaction_saved(self) -> bool:
        return bool(self.delivery_code & DEL_CODE_TRANSACTION_SAVED)

    @property
    def stop_requested(self) -> bool:
        return bool(self.delivery_status & DEL_STATUS_STOP_REQUEST)

    @property
    def end_requested(self) -> bool:
        return bool(self.delivery_status & DEL_STATUS_END_REQUEST)

    @property
    def is_paused(self) -> bool:
        # Theo tài liệu, Delivery Active có thể vẫn bật khi Flow Active đã tắt.
        return self.delivery_active and not self.flow_active


@dataclass(frozen=True, slots=True)
class FieldValue:
    field_number: int
    raw: bytes
    return_code: int
    device_status: int


@dataclass(frozen=True, slots=True)
class DeliveryCommandResult:
    success: bool
    state: str
    message: str
    return_code: int | None = None
    raw_volume: int | None = None
    decimals: int | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class LastDeliveryDetails:
    sale_number: int | None
    product_number: int | None
    start_time: str | None
    finish_time: str | None
    gross_quantity: Decimal | None
    net_quantity: Decimal | None


@dataclass(frozen=True, slots=True)
class TransactionRecord:
    temperature: float
    customer_id: int
    sale_number: int
    gross_raw: int
    net_raw: int
    status: int
    compensation_type: int
    date_format: int
    decimals: int
    product: int
    quantity_units: int
    temperature_scale: int
    date_time: str
    gross_volume: Decimal
    net_volume: Decimal
    raw_payload: bytes


@dataclass(frozen=True, slots=True)
class TransactionAcknowledgement:
    success: bool
    sale_number: int
    return_code: int | None
    state: str
    message: str


@dataclass(frozen=True, slots=True)
class TicketDocument:
    lines: tuple[str, ...]
    truncated: bool = False

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass(frozen=True, slots=True)
class FieldParameterCatalog:
    """Field metadata returned by LCR.iQ Message 0x7A.

    Arrays are positional: index is the device field number. A catalog is
    complete only when all three parameter arrays have equal lengths.
    """

    field_types: tuple[int, ...]
    field_widths: tuple[int, ...]
    edit_security_levels: tuple[int, ...]
    blocks_read: int

    @property
    def field_count(self) -> int:
        return min(len(self.field_types), len(self.field_widths), len(self.edit_security_levels))

    @property
    def complete(self) -> bool:
        return len(self.field_types) == len(self.field_widths) == len(self.edit_security_levels)
