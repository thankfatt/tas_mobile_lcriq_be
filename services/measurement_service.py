"""Read-only measurements documented for LCR.iQ by LCP Revision L."""

from __future__ import annotations

import math
import struct
from decimal import Decimal
from typing import Any

from .exceptions import DeviceCommandRejectedError, InvalidDeviceResponseError
from .volume_scaling import VOLUME_DECIMAL_PLACES_BY_LIST_VALUE, volume_decimal_places


VOLUME_FIELDS = {
    "gross_quantity": 2,
    "net_quantity": 3,
    "flow_rate": 4,
    "gross_totalizer": 17,
    "net_totalizer": 18,
    "gross_count": 44,
    "net_count": 45,
}
# Public alias retained for compatibility with existing imports/tests.
VOLUME_DECIMALS = VOLUME_DECIMAL_PLACES_BY_LIST_VALUE
QUANTITY_UNITS = {
    0: "gallon",
    1: "litre",
    2: "cubic meter",
    3: "pound",
    4: "kilogram",
    5: "barrel",
    6: "OTHER",
}  # LCP List 4
RATE_BASES = {0: "second", 1: "minute", 2: "hour"}  # LCP List 11
TEMPERATURE_UNITS = {0: "°C", 1: "°F"}  # LCP List 10


class MeasurementService:
    """Read and decode the documented measurement fields in the caller's session."""

    def __init__(self, device: Any) -> None:
        self.device = device
        self.warnings: list[dict[str, Any]] = []

    def read_measurements(self) -> dict[str, Any]:
        # Field 39 is an enum index, not the decimal count itself.
        decimal_code = self._read_byte_field(39, "volume_decimals")
        decimal_places = volume_decimal_places(decimal_code) if decimal_code is not None else None
        quantity_unit_code = self._read_byte_field(38, "quantity_units")
        quantity_unit = QUANTITY_UNITS.get(quantity_unit_code) if quantity_unit_code is not None else None
        rate_base_code = self._read_byte_field(41, "flow_rate_base")
        rate_base = RATE_BASES.get(rate_base_code) if rate_base_code is not None else None
        for number, label, code, mapping in (
            (39, "volume_decimals", decimal_code, VOLUME_DECIMALS),
            (38, "quantity_units", quantity_unit_code, QUANTITY_UNITS),
            (41, "flow_rate_base", rate_base_code, RATE_BASES),
        ):
            if code is not None and code not in mapping:
                self.warnings.append({
                    "field": label, "sourceField": number,
                    "status": "UNKNOWN", "rawValue": code,
                    "message": "LCP enum value is not defined by the referenced list.",
                })

        fields: dict[str, dict[str, Any]] = {}
        for key, number in VOLUME_FIELDS.items():
            raw = self._read_raw_field(number, key, 4)
            if raw is None:
                warning = self._last_warning_for_field(number) or {}
                fields[key] = self._error_field(
                    number, "VOLUME", "ERROR", error=warning.get("message"),
                    return_code=warning.get("returnCode"),
                )
                continue
            raw_value = struct.unpack(">i", raw)[0]
            unit = quantity_unit
            unit_sources = [38]
            if key == "flow_rate":
                unit = f"{quantity_unit}/{rate_base}" if quantity_unit and rate_base else None
                unit_sources = [38, 41]
            fields[key] = self._volume_field(
                number, raw, raw_value, decimal_places, unit, unit_sources
            )

        prover_raw = self._read_raw_field(46, "prover_quantity", 4)
        fields["prover_quantity"] = (
            # Field 46 is documented as a prover quantity, but Revision L does
            # not explicitly bind its unit to Field 38; retain the value and
            # leave its unit UNKNOWN instead of assuming the screen's example.
            self._float_field(46, prover_raw, "SFLOAT+3", 3, None, None)
            if prover_raw is not None else self._failed_field(46, "SFLOAT+3")
        )
        if prover_raw is not None:
            prover_reason = (
                "Field 46 unit source is not specified in the reviewed LCP field definition."
            )
            fields["prover_quantity"]["reason"] = prover_reason
            self.warnings.append({
                "field": "prover_quantity", "sourceField": 46,
                "status": "UNKNOWN", "message": prover_reason,
            })

        temperature_raw = self._read_raw_field(7, "temperature", 4, optional=True)
        if temperature_raw is None:
            temperature_error = self._last_warning_for_field(7)
            if temperature_error and temperature_error.get("returnCode") == 67:
                fields["temperature"] = self._error_field(
                    7, "SFLOAT+1", "UNAVAILABLE", error=temperature_error["message"],
                    return_code=67,
                )
            elif temperature_error:
                fields["temperature"] = self._error_field(
                    7, "SFLOAT+1", "ERROR", error=temperature_error["message"],
                    return_code=temperature_error.get("returnCode"),
                )
            else:
                fields["temperature"] = self._unknown_field(7, "SFLOAT+1", 4)
        else:
            temperature_unit_code = self._read_byte_field(35, "temperature_units")
            temperature_unit = (
                TEMPERATURE_UNITS.get(temperature_unit_code)
                if temperature_unit_code is not None else None
            )
            if temperature_unit_code is not None and temperature_unit is None:
                self.warnings.append({
                    "field": "temperature_units", "sourceField": 35,
                    "status": "UNKNOWN", "rawValue": temperature_unit_code,
                    "message": "LCP enum value is not defined by the referenced list.",
                })
            fields["temperature"] = self._float_field(
                7, temperature_raw, "SFLOAT+1", 1, temperature_unit, 35
            )

        # The protocol documents Field 130 as Average Density, not the screen's
        # Raw Density. No field is documented for Raw Density Temperature.
        density_reason = (
            "Field 130 is documented as Average Density; equivalence to screen Raw Density is unverified."
        )
        fields["density"] = self._unknown_field(None, None, None, reason=density_reason)
        self.warnings.append({
            "field": "density", "sourceField": None,
            "status": "UNKNOWN", "message": density_reason,
        })
        density_temperature_reason = "No confirmed LCP field mapping for Raw Density Temperature."
        fields["raw_density_temperature"] = self._unknown_field(
            None, None, None, reason=density_temperature_reason
        )
        self.warnings.append({
            "field": "raw_density_temperature", "sourceField": None,
            "status": "UNKNOWN", "message": density_temperature_reason,
        })

        data_quality = "PARTIAL" if any(
            item["status"] != "OK" for item in fields.values()
        ) else "GOOD"
        return {"fields": fields, "data_quality": data_quality, "warnings": self.warnings}

    def _read_byte_field(self, field_number: int, label: str) -> int | None:
        raw = self._read_raw_field(field_number, label, 1)
        return raw[0] if raw is not None else None

    def _read_raw_field(
        self, field_number: int, label: str, width: int, *, optional: bool = False
    ) -> bytes | None:
        try:
            field = self.device.get_field(field_number)
        except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
            warning: dict[str, Any] = {
                "field": label,
                "sourceField": field_number,
                "status": "UNAVAILABLE" if optional and getattr(exc, "return_code", None) == 67 else "ERROR",
                "message": str(exc),
            }
            if isinstance(exc, DeviceCommandRejectedError):
                warning["messageId"] = exc.message_id
                warning["returnCode"] = exc.return_code
            self.warnings.append(warning)
            return None
        if len(field.raw) != width:
            message = f"Field {field_number} expected {width} bytes, received {len(field.raw)}"
            self.warnings.append({
                "field": label, "sourceField": field_number,
                "status": "ERROR", "message": message,
            })
            return None
        return field.raw

    def _volume_field(
        self,
        field_number: int,
        raw: bytes,
        raw_value: int,
        decimal_places: int | None,
        unit: str | None,
        unit_sources: list[int],
    ) -> dict[str, Any]:
        value = Decimal(raw_value).scaleb(-decimal_places) if decimal_places is not None else None
        status = "OK" if value is not None and unit is not None else "UNKNOWN"
        if decimal_places is None:
            reason = "Field 39 did not provide a documented volume decimal setting."
        elif unit is None:
            reason = "A documented unit value could not be resolved from Fields 38/41."
        else:
            reason = None
        display = f"{value:.{decimal_places}f} {unit}" if value is not None and unit else (
            f"{value:.{decimal_places}f} (unit UNKNOWN)" if value is not None else "UNKNOWN"
        )
        return {
            "value": value,
            "displayValue": display,
            "sourceField": field_number,
            "dataType": "VOLUME",
            "widthBytes": 4,
            "unit": unit,
            "unitSourceFields": unit_sources,
            "decimalPlaces": decimal_places,
            "decimalPlacesSourceField": 39,
            "rawValue": raw_value,
            "rawHex": raw.hex(" "),
            "status": status,
            **({"reason": reason} if reason else {}),
        }

    def _float_field(
        self,
        field_number: int,
        raw: bytes,
        data_type: str,
        display_places: int,
        unit: str | None,
        unit_source: int | None,
    ) -> dict[str, Any]:
        value = struct.unpack(">f", raw)[0]
        if not math.isfinite(value):
            warning = {
                "sourceField": field_number, "status": "ERROR",
                "message": "LCP float is not finite.",
            }
            self.warnings.append(warning)
            return self._error_field(
                field_number, data_type, "ERROR", error=warning["message"],
                raw_hex=raw.hex(" "),
            )
        status = "OK" if unit is not None else "UNKNOWN"
        return {
            "value": value,
            "displayValue": f"{value:.{display_places}f} {unit}" if unit else f"{value:.{display_places}f} (unit UNKNOWN)",
            "sourceField": field_number,
            "dataType": data_type,
            "widthBytes": 4,
            "unit": unit,
            "unitSourceField": unit_source,
            "displayDecimalPlaces": display_places,
            "rawHex": raw.hex(" "),
            "status": status,
            **({"reason": "The documented unit field is unavailable or has an unknown value."} if unit is None else {}),
        }

    def _error_field(
        self,
        field_number: int,
        data_type: str,
        status: str,
        *,
        error: str | None = None,
        return_code: int | None = None,
        raw_hex: str | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "value": None, "displayValue": status, "sourceField": field_number,
            "dataType": data_type, "widthBytes": 4, "unit": None,
            "status": status,
        }
        if error:
            result["error"] = error
        if return_code is not None:
            result["returnCode"] = return_code
        if raw_hex is not None:
            result["rawHex"] = raw_hex
        return result

    @staticmethod
    def _unknown_field(
        source_field: int | None,
        data_type: str | None,
        width: int | None,
        *,
        reason: str | None = None,
    ) -> dict[str, Any]:
        result = {
            "value": None, "displayValue": "UNKNOWN", "sourceField": source_field,
            "dataType": data_type, "widthBytes": width, "unit": None,
            "status": "UNKNOWN",
        }
        if reason:
            result["reason"] = reason
        return result

    def _last_warning_for_field(self, field_number: int) -> dict[str, Any] | None:
        return next(
            (warning for warning in reversed(self.warnings)
             if warning.get("sourceField") == field_number),
            None,
        )

    def _failed_field(self, field_number: int, data_type: str) -> dict[str, Any]:
        warning = self._last_warning_for_field(field_number) or {}
        return self._error_field(
            field_number, data_type, "ERROR", error=warning.get("message"),
            return_code=warning.get("returnCode"),
        )
