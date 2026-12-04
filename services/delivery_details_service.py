"""Read and decode documented Delivery Details fields."""
from __future__ import annotations

import struct
from decimal import Decimal
from typing import Any

from .exceptions import DeviceCommandRejectedError, InvalidDeviceResponseError
from .volume_scaling import volume_decimal_places

VOLUMES = {"gross_quantity": 2, "net_quantity": 3, "gross_preset": 5,
           "net_preset": 6, "shift_gross": 13, "shift_net": 14,
           "gross_totalizer": 17, "net_totalizer": 18}
PRESET_TYPES = {0: "Clear", 1: "Multiple", 2: "Retain", 3: "Inventory", 4: "Required"}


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
        for name, number, mapping in (("product_number",0,{i:i+1 for i in range(16)}),("preset_type",27,PRESET_TYPES)):
            try:
                raw=self.device.get_field(number).raw
                if len(raw)!=1: raise InvalidDeviceResponseError(f"Field {number} cần 1 byte")
                code=raw[0]; known=code in mapping
                fields[name]={"value":mapping.get(code),"displayValue":str(mapping[code]) if known else "UNKNOWN",
                    "sourceField":number,"dataType":"LIST","widthBytes":1,"rawValue":code,
                    "rawHex":raw.hex(" "),"status":"OK" if known else "UNKNOWN"}
                if not known: warnings.append({"sourceField":number,"status":"UNKNOWN","rawValue":code})
            except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
                fields[name]=self._error(number,"LIST",1,str(exc)); warnings.append({"sourceField":number,"status":"ERROR","message":str(exc)})
        return {"fields":fields,"warnings":warnings,"data_quality":"PARTIAL" if warnings else "GOOD"}

    @staticmethod
    def _error(number, kind, width, message):
        return {"value":None,"displayValue":"UNKNOWN","sourceField":number,"dataType":kind,"widthBytes":width,"rawValue":None,"status":"ERROR","error":message}
