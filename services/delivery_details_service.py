"""Read and decode documented Delivery Details fields."""
from __future__ import annotations

import struct
from decimal import Decimal
from typing import Any

from .constants import RC_FIELD_NOT_SET_IN_MODE, RC_INVALID_FIELD_NUMBER
from .exceptions import DeviceCommandRejectedError, InvalidDeviceResponseError
from .volume_scaling import volume_decimal_places

VOLUMES = {"gross_quantity": 2, "net_quantity": 3, "gross_preset": 5,
           "net_preset": 6, "shift_gross": 13, "shift_net": 14,
           "gross_totalizer": 17, "net_totalizer": 18}
PRESET_TYPES = {0: "Clear", 1: "Multiple", 2: "Retain", 3: "Inventory", 4: "Required"}
PRODUCT_TYPES = {
    0: "Ammonia",
    1: "Aviation Fuel",
    2: "Distillate",
    3: "Gasoline",
    4: "Methanol",
    5: "LPG",
    6: "Lubricating Oil",
    7: "No Product Type Associated",
}


def map_product_type(raw_value: int | None) -> dict[str, Any]:
    """Decode LCP List 2 while retaining the original one-byte value."""
    if raw_value is None:
        return {"value": None, "displayValue": None, "rawValue": None, "status": "UNAVAILABLE"}
    if raw_value not in PRODUCT_TYPES:
        return {"value": None, "displayValue": "Unknown Product Type", "rawValue": raw_value, "status": "UNKNOWN"}
    label = PRODUCT_TYPES[raw_value]
    return {"value": label, "displayValue": label, "rawValue": raw_value, "status": "OK"}


class DeliveryDetailsService:
    def __init__(self, device: Any):
        self.device = device

    def read(self) -> dict[str, Any]:
        warnings = []
        fields: dict[str, Any] = {}
        try:
            f39 = self.device.get_field(39)
            decimals = volume_decimal_places(f39.raw[0]) if len(f39.raw) == 1 else None
        except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
            decimals = None
            warnings.append({"sourceField": 39, "status": "ERROR", "message": str(exc)})
        for name, number in VOLUMES.items():
            try:
                raw = self.device.get_field(number).raw
                if len(raw) != 4: raise InvalidDeviceResponseError(f"Field {number} cần 4 byte")
                integer = struct.unpack(">i", raw)[0]
                value = Decimal(integer).scaleb(-decimals) if decimals is not None else None
                fields[name] = {"value": value, "displayValue": format(value, "f") if value is not None else "UNKNOWN",
                    "sourceField": number, "dataType": "VOLUME", "widthBytes": 4,
                    "decimalPlaces": decimals, "decimalPlacesSourceField": 39,
                    "rawValue": integer, "rawHex": raw.hex(" "), "status": "OK" if value is not None else "UNKNOWN"}
                if value is None: warnings.append({"sourceField": number,"status":"UNKNOWN","message":"Field 39 scale unavailable or unknown"})
            except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
                fields[name] = self._error(number, "VOLUME", 4, str(exc)); warnings.append({"sourceField":number,"status":"ERROR","message":str(exc)})
        for name, number, mapping in (("product_number",0,{i:i+1 for i in range(16)}),("preset_type",27,PRESET_TYPES),("product_type",94,PRODUCT_TYPES)):
            try:
                raw=self.device.get_field(number).raw
                if len(raw) == 0 and name == "product_type":
                    fields[name] = {"value": None, "displayValue": None, "sourceField": number,
                        "dataType": "LIST", "listNumber": 2, "widthBytes": 1,
                        "rawValue": None, "rawHex": None, "status": "UNAVAILABLE",
                        "error": "Get Field Data response did not include the Product Type byte"}
                    warnings.append({"sourceField": number, "status": "UNAVAILABLE", "message": "Product Type field data is missing"})
                    continue
                if len(raw)!=1: raise InvalidDeviceResponseError(f"Field {number} cần 1 byte")
                code=raw[0]; known=code in mapping
                if name == "product_type":
                    decoded = map_product_type(code)
                    fields[name] = {**decoded, "sourceField": number, "dataType": "LIST", "listNumber": 2,
                        "widthBytes": 1, "rawHex": raw.hex(" ")}
                else:
                    fields[name]={"value":mapping.get(code),"displayValue":str(mapping[code]) if known else "UNKNOWN",
                        "sourceField":number,"dataType":"LIST","widthBytes":1,"rawValue":code,
                        "rawHex":raw.hex(" "),"status":"OK" if known else "UNKNOWN"}
                if not known: warnings.append({"sourceField":number,"status":"UNKNOWN","rawValue":code})
            except DeviceCommandRejectedError as exc:
                if name == "product_type" and exc.return_code in (RC_INVALID_FIELD_NUMBER, RC_FIELD_NOT_SET_IN_MODE):
                    fields[name] = {"value": None, "displayValue": None, "sourceField": number,
                        "dataType": "LIST", "listNumber": 2, "widthBytes": 1,
                        "rawValue": None, "rawHex": None, "status": "UNSUPPORTED", "error": str(exc)}
                    warnings.append({"sourceField": number, "status": "UNSUPPORTED", "message": str(exc)})
                else:
                    fields[name]=self._error(number,"LIST",1,str(exc)); warnings.append({"sourceField":number,"status":"ERROR","message":str(exc)})
            except InvalidDeviceResponseError as exc:
                fields[name]=self._error(number,"LIST",1,str(exc)); warnings.append({"sourceField":number,"status":"ERROR","message":str(exc)})
        return {"fields":fields,"warnings":warnings,"data_quality":"PARTIAL" if warnings else "GOOD"}

    @staticmethod
    def _error(number, kind, width, message):
        return {"value":None,"displayValue":"UNKNOWN","sourceField":number,"dataType":kind,"widthBytes":width,"rawValue":None,"status":"ERROR","error":message}
