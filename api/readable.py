"""Additive user-facing labels for documented LCR.iQ read values."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from services.constants import (
    DEL_CODE_BEGIN_DELIVERY, DEL_CODE_DELIVERY_ACTIVE, DEL_CODE_FLOW_ACTIVE,
    DEL_CODE_GROSS_PRESET, DEL_CODE_GROSS_PRESET_REACHED,
    DEL_CODE_CALIBRATION_EVENT, DEL_CODE_CONFIGURATION_EVENT,
    DEL_CODE_NET_PRESET, DEL_CODE_NET_PRESET_REACHED,
    DEL_CODE_NEW_DELIVERY_QUEUED, DEL_CODE_NONCRITICAL_DATA_ACCESS_ERROR,
    DEL_CODE_SHIFT_TICKET_PENDING,
    DEL_CODE_SOLENOID_1_CLOSED, DEL_CODE_TEMPERATURE_COMPENSATED,
    DEL_CODE_TICKET_PENDING, DEL_CODE_TRANSACTION_SAVED,
    DEL_STATUS_COMPENSATION_SETUP_ERROR, DEL_STATUS_CRITICAL_DATA_ACCESS_ERROR,
    DEL_STATUS_END_REQUEST, DEL_STATUS_LAP_PAD_DISCONNECTED,
    DEL_STATUS_METER_CALIBRATION_ERROR, DEL_STATUS_NO_FLOW,
    DEL_STATUS_PRESET_FIELD_ERROR, DEL_STATUS_PRESET_REACHED,
    DEL_STATUS_PRINTER_OFFLINE_OR_BUSY, DEL_STATUS_PROGRAM_CHECKSUM_ERROR,
    DEL_STATUS_POWER_FAILURE_OVER_15_SECONDS, DEL_STATUS_PULSER_REVERSALS,
    DEL_STATUS_STOP_REQUEST, DEL_STATUS_TEMPERATURE_HARDWARE_ERROR,
    DEL_STATUS_TEMPERATURE_OUT_OF_RANGE, DEL_STATUS_WATCHDOG_RESET,
)

RETURN_CODE_VI = {
    0: "Yêu cầu hoàn thành thành công",
    # LCP Internal Messages cho biết RC 67 là giá trị không hợp lệ của Field 57.
    67: "Giá trị Field 57 (compensation type) không hợp lệ theo LCP",
}

# English identifiers from project docs plus the field names supplied by the
# user. Names do not imply a confirmed type-code or value decoder.
FIELD_IDENTITIES = {
    0: ("ProductNumber_DL", "Mã sản phẩm"),
    2: ("GrossQty_NE", "Sản lượng tổng của lần giao hiện tại"),
    3: ("NetQty_NE", "Sản lượng đã bù trừ nhiệt độ"),
    4: ("FlowRate_NE", "Lưu lượng"),
    7: ("Temp_NE", "Nhiệt độ sản phẩm"),
    13: ("ShiftGross_NE", "Tổng gross trong ca"),
    14: ("ShiftNet_NE", "Tổng net trong ca"),
    15: ("ShiftDeliveries_NE", "Số lần giao trong ca"),
    17: ("GrossTotal", "Tổng sản lượng Gross tích lũy của sản phẩm"),
    18: ("NetTotal", "NetTotal; mô tả cần được xác nhận"),
    22: ("SaleNumber", "Số giao dịch"),
    39: ("Decimals", "Số chữ số thập phân của VOLUME"),
    44: ("GrossCount", "Sản lượng tổng không âm, khớp bộ đếm điện tử trong điều kiện được mô tả"),
    45: ("NetCount", "Sản lượng thực không âm, khớp bộ đếm điện tử trong điều kiện được mô tả"),
    57: ("CompensationType", "Loại bù; giá trị chưa được giải mã"),
    262: ("LastGrossQty", "Sản lượng gross gần nhất"),
    263: ("LastNetQty", "Sản lượng net gần nhất"),
}

# The project LCP mapping documentation confirms these protocol type names.
# It does not confirm type/width for the other user-requested fields.
FIELD_PROTOCOL_TYPES = {2: "VOLUME", 3: "VOLUME", 13: "VOLUME", 14: "VOLUME"}
FIELD_MAPPING_STATUS = {
    2: "DOCUMENTED_IN_PROJECT; SCREEN_BINDING_UNVERIFIED",
    3: "DOCUMENTED_IN_PROJECT; SCREEN_BINDING_UNVERIFIED",
    13: "DOCUMENTED_IN_PROJECT; SCREEN_BINDING_UNVERIFIED",
    14: "DOCUMENTED_IN_PROJECT; SCREEN_BINDING_UNVERIFIED",
    17: "USER_SUPPLIED; NOT_VERIFIED_IN_PROJECT_DOCS",
    18: "USER_SUPPLIED; NOT_VERIFIED_IN_PROJECT_DOCS",
    44: "USER_SUPPLIED; NOT_VERIFIED_IN_PROJECT_DOCS",
    45: "USER_SUPPLIED; NOT_VERIFIED_IN_PROJECT_DOCS",
}

DELIVERY_CODE_LABELS = {
    DEL_CODE_TICKET_PENDING: "Có ticket đang chờ",
    DEL_CODE_SHIFT_TICKET_PENDING: "Có shift ticket đang chờ",
    DEL_CODE_NEW_DELIVERY_QUEUED: "Có delivery mới trong hàng đợi",
    DEL_CODE_FLOW_ACTIVE: "Đang có dòng chảy",
    DEL_CODE_DELIVERY_ACTIVE: "Delivery đang hoạt động",
    DEL_CODE_GROSS_PRESET: "Đang dùng gross preset",
    DEL_CODE_NET_PRESET: "Đang dùng net preset",
    DEL_CODE_GROSS_PRESET_REACHED: "Đã đạt gross preset",
    DEL_CODE_NET_PRESET_REACHED: "Đã đạt net preset",
    DEL_CODE_TEMPERATURE_COMPENSATED: "Đang áp dụng bù nhiệt độ",
    DEL_CODE_SOLENOID_1_CLOSED: "Solenoid 1 đóng",
    DEL_CODE_BEGIN_DELIVERY: "Đang bắt đầu delivery",
    DEL_CODE_NONCRITICAL_DATA_ACCESS_ERROR: "Lỗi truy cập dữ liệu không nghiêm trọng",
    DEL_CODE_CONFIGURATION_EVENT: "Có sự kiện cấu hình",
    DEL_CODE_CALIBRATION_EVENT: "Có sự kiện calibration",
    DEL_CODE_TRANSACTION_SAVED: "Transaction đã được lưu",
}

DELIVERY_STATUS_LABELS = {
    DEL_STATUS_PROGRAM_CHECKSUM_ERROR: "Lỗi checksum chương trình",
    DEL_STATUS_TEMPERATURE_HARDWARE_ERROR: "Lỗi phần cứng nhiệt độ",
    DEL_STATUS_WATCHDOG_RESET: "Watchdog đã reset",
    DEL_STATUS_COMPENSATION_SETUP_ERROR: "Lỗi cấu hình bù",
    DEL_STATUS_TEMPERATURE_OUT_OF_RANGE: "Nhiệt độ ngoài phạm vi",
    DEL_STATUS_METER_CALIBRATION_ERROR: "Lỗi hiệu chuẩn meter",
    DEL_STATUS_PULSER_REVERSALS: "Phát hiện pulser đảo chiều",
    DEL_STATUS_PRESET_REACHED: "Đã đạt preset",
    DEL_STATUS_NO_FLOW: "Không có dòng chảy",
    DEL_STATUS_STOP_REQUEST: "Có yêu cầu Stop",
    DEL_STATUS_END_REQUEST: "Có yêu cầu End",
    DEL_STATUS_POWER_FAILURE_OVER_15_SECONDS: "Mất nguồn trên 15 giây",
    DEL_STATUS_PRESET_FIELD_ERROR: "Lỗi field preset",
    DEL_STATUS_LAP_PAD_DISCONNECTED: "LAP pad bị ngắt kết nối",
    DEL_STATUS_PRINTER_OFFLINE_OR_BUSY: "Printer offline hoặc bận",
    DEL_STATUS_CRITICAL_DATA_ACCESS_ERROR: "Lỗi truy cập dữ liệu nghiêm trọng",
}


def _bit_values(raw: int, labels: dict[int, str]) -> list[dict[str, Any]]:
    return [{"bit": bit.bit_length() - 1, "label_vi": label, "active": bool(raw & bit)} for bit, label in labels.items()]


def decode_return_code(value: int | None) -> dict[str, Any]:
    if value is None:
        return {"value": None, "hex": None, "label_vi": "UNKNOWN", "known": False}
    known = value in RETURN_CODE_VI
    return {"value": value, "hex": f"0x{value:02X}", "label_vi": RETURN_CODE_VI.get(value, "UNKNOWN"), "known": known}


def decode_field_type(value: int) -> dict[str, Any]:
    """The local protocol/manual review has no confirmed field-type enum map."""
    return {"value": value, "hex": f"0x{value:02X}", "label_vi": "UNKNOWN", "known": False}


def field_identity(field_number: int) -> dict[str, Any]:
    identity = FIELD_IDENTITIES.get(field_number)
    return {
        "field_number": field_number,
        "field_name": identity[0] if identity else "UNKNOWN",
        "label_vi": identity[1] if identity else "UNKNOWN",
        "known": identity is not None,
        "mapping_status": FIELD_MAPPING_STATUS.get(field_number, "UNVERIFIED" if identity is None else "DOCUMENTED_IN_PROJECT"),
    }


def readable_field(field_number: int, raw: bytes) -> dict[str, Any]:
    """Expose raw bytes safely; field value decoding needs a confirmed type map."""
    return {
        **field_identity(field_number),
        "data_type": {
            "value": FIELD_PROTOCOL_TYPES.get(field_number),
            "known": field_number in FIELD_PROTOCOL_TYPES,
        },
        "value": {
            "raw_bytes": list(raw),
            "raw_hex": raw.hex(" "),
            "label_vi": "UNKNOWN",
            "known": False,
        },
    }


def decode_field_value(
    field_number: int,
    raw: bytes,
    *,
    volume_decimals: int | None = None,
) -> dict[str, Any]:
    """Decode only VOLUME fields whose protocol type is documented in-project.

    Other requested fields remain raw until their type and width are confirmed.
    """
    if field_number not in FIELD_PROTOCOL_TYPES:
        return {
            "value": None,
            "known": False,
            "label_vi": "UNKNOWN; cần xác nhận kiểu và độ rộng field trước khi giải mã",
        }
    if len(raw) != 4:
        return {
            "value": None,
            "known": False,
            "data_type": "VOLUME",
            "raw_width": len(raw),
            "label_vi": "UNKNOWN; độ rộng khác 4 byte nên chưa giải mã",
        }

    raw_integer = int.from_bytes(raw, byteorder="big", signed=True)
    if volume_decimals is None:
        return {
            "value": None,
            "raw_integer": raw_integer,
            "known": False,
            "data_type": "VOLUME",
            "scale_field": 39,
            "label_vi": "Chưa scale được; cần đọc Field 39",
        }

    scaled_value = Decimal(raw_integer) / (Decimal(10) ** volume_decimals)
    return {
        "value": format(scaled_value, "f"),
        "raw_integer": raw_integer,
        "known": True,
        "data_type": "VOLUME",
        "volume_decimals": volume_decimals,
        "unit": None,
        "label_vi": "Giá trị VOLUME đã scale theo Field 39; đơn vị chưa được xác nhận",
    }


def readable_data(data: Any) -> dict[str, Any]:
    """Build additive Vietnamese interpretation; preserve unknown raw values."""
    if not isinstance(data, dict):
        return {"value": data}
    result: dict[str, Any] = {}
    if "product_name" in data:
        result["product_name"] = {"value": data["product_name"], "label_vi": "Tên thiết bị/firmware do thiết bị trả về"}
    if "product_id" in data:
        result["product_id"] = {"value": data["product_id"], "hex": f"0x{data['product_id']:02X}"}
    if "major" in data and "minor" in data:
        result["firmware"] = {"major": data["major"], "minor": data["minor"], "display": f"{data['major']}.{data['minor']}", "label_vi": "Phiên bản firmware"}
    if "return_code" in data:
        result["return_code"] = decode_return_code(data["return_code"])
    if "device_status" in data:
        raw = data["device_status"]
        result["device_status"] = {"value": raw, "hex": f"0x{raw:02X}", "label_vi": "UNKNOWN"}
    if "printer_status" in data:
        raw = data["printer_status"]
        result["printer_status"] = {"value": raw, "hex": f"0x{raw:02X}", "label_vi": "UNKNOWN"}
    if "delivery_code" in data:
        raw = data["delivery_code"]
        result["delivery_code"] = {"value": raw, "hex": f"0x{raw:04X}", "flags": _bit_values(raw, DELIVERY_CODE_LABELS)}
    if "delivery_status" in data and isinstance(data["delivery_status"], int):
        raw = data["delivery_status"]
        result["delivery_status"] = {"value": raw, "hex": f"0x{raw:04X}", "flags": _bit_values(raw, DELIVERY_STATUS_LABELS)}
    if "temperature" in data:
        result["temperature"] = {"value": data["temperature"], "label_vi": "Nhiệt độ đọc từ Field 7"}
    if "measurement_warnings" in data:
        warnings = []
        for warning in data["measurement_warnings"] or []:
            if not isinstance(warning, dict):
                warnings.append({"value": warning, "label_vi": "UNKNOWN"})
                continue
            return_code = warning.get("return_code")
            warnings.append({
                **warning,
                "return_code_decoded": decode_return_code(return_code),
                "label_vi": "Không đọc được một phép đo; các dữ liệu khác vẫn có thể sử dụng",
            })
        result["measurement_warnings"] = warnings
    for name in ("flow_rate", "gross_volume", "net_volume"):
        if name in data:
            result[name] = {"value": data[name], "label_vi": {"flow_rate": "Lưu lượng", "gross_volume": "Thể tích gross", "net_volume": "Thể tích net"}[name]}
    return result
