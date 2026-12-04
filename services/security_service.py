"""Read-only decoding for the supported LCR.iQ Security screen fields."""

from __future__ import annotations

from typing import Any

from .device_service import DeviceService
from .exceptions import DeviceCommandRejectedError, InvalidDeviceResponseError


def decode_security_field(field_number: int, raw: bytes) -> dict[str, Any]:
    """Decode only list fields whose enum values are documented by LCP Rev L."""
    if len(raw) != 1:
        raise InvalidDeviceResponseError(
            f"Security Field {field_number} requires 1 byte, received {len(raw)}"
        )
    value = raw[0]
    enums = {
        19: {0: "MM/DD/YY", 1: "DD/MM/YY"},
        73: {0: "LOCKED", 1: "UNLOCKED"},
        275: {0: "NONE", 1: "MAIN_MENU", 2: "SETUP_MENU"},
    }
    if field_number not in enums:
        raise ValueError(f"Unsupported Security field: {field_number}")
    return {"value": value, "displayValue": enums[field_number].get(value, "UNKNOWN")}


class SecurityService:
    """Reads the three documented, non-secret Security screen list fields."""

    FIELDS = (("date_format", 19, False), ("user_security", 73, False),
              ("menu_access_protection", 275, True))

    def __init__(self, device: DeviceService) -> None:
        self.device = device

    def read_security(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, field_number, extended in self.FIELDS:
            try:
                field = (self.device.get_extended_field(field_number) if extended
                         else self.device.get_field(field_number))
                decoded = decode_security_field(field_number, field.raw)
                result[key] = {**decoded, "sourceField": field_number, "status": "OK"}
            except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
                result[key] = {
                    "value": None, "displayValue": None, "sourceField": field_number,
                    "status": "ERROR", "error": str(exc),
                }
        return result
