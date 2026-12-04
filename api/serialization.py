"""Chuyển business models thành kiểu dữ liệu JSON có thể trả qua HTTP."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from services.models import DeliveryStatus


def to_primitive(value: Any) -> Any:
    """Chuyển dataclass/Decimal/bytes và collection thành JSON-friendly values.

    Decimal được trả về dạng string để không làm mất độ chính xác volume.
    Bytes chỉ xuất dưới dạng HEX để tránh cố giải mã dữ liệu nhị phân thành text.
    """
    if is_dataclass(value) and not isinstance(value, type):
        result = asdict(value)
        # Các cờ dưới đây là computed properties của DeliveryStatus, không
        # xuất hiện trong dataclasses.asdict() nhưng hữu ích cho frontend.
        if isinstance(value, DeliveryStatus):
            for name in (
                "flow_active", "delivery_active", "beginning", "queued",
                "ticket_pending", "transaction_saved", "stop_requested",
                "end_requested", "is_paused",
            ):
                result[name] = getattr(value, name)
        return to_primitive(result)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex(" ")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): to_primitive(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_primitive(item) for item in value]
    return value
