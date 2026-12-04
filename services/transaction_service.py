"""Business service đọc transaction cũ nhất, acknowledge và đọc ticket."""

from __future__ import annotations

import math
import struct
from decimal import Decimal

from lcp.client import LCPClient
from lcp.exceptions import CommandOutcomeUnknownError

from ._base import BaseDeviceService
from .measurement_service import QUANTITY_UNITS, TEMPERATURE_UNITS
from .constants import (
    MSG_DELETE_TRANSACTION,
    MSG_GET_FIRST_TICKET_LINE,
    MSG_GET_NEXT_TICKET_LINE,
    MSG_GET_TRANSACTION,
    FIELD_DELIVERY_FINISH,
    FIELD_DELIVERY_START,
    FIELD_LAST_GROSS_QUANTITY,
    FIELD_LAST_NET_QUANTITY,
    FIELD_PRODUCT_NUMBER,
    FIELD_SALE_NUMBER,
    RC_END_OF_TRANSACTION_LIST,
)
from .coordinator import DeviceOperationCoordinator
from .device_service import DeviceService
from .exceptions import (
    DeviceCommandRejectedError,
    InvalidDeviceResponseError,
    TransactionChangedError,
)
from .models import LastDeliveryDetails, TicketDocument, TransactionAcknowledgement, TransactionRecord


class TransactionService(BaseDeviceService):
    """Đọc và xử lý transaction/ticket theo Message ID trong tài liệu.

    `0x2A` luôn trả transaction cũ nhất. Đọc nhiều lần mà không xóa/acknowledge
    không làm thiết bị chuyển sang bản ghi tiếp theo. Vì vậy service chủ động
    cung cấp thao tác đọc một bản ghi và thao tác xóa có xác nhận riêng.
    """

    # Offset tính từ đầu response payload, bao gồm Return Code.
    # LCP offsets/sizes are hexadecimal: response total 0x2F = 47 bytes.
    MIN_TRANSACTION_PAYLOAD_LENGTH = 0x2F

    def __init__(
        self,
        client: LCPClient,
        coordinator: DeviceOperationCoordinator | None = None,
        device_service: DeviceService | None = None,
    ) -> None:
        shared_coordinator = coordinator or DeviceOperationCoordinator()
        super().__init__(client, shared_coordinator)
        self.device_service = device_service or DeviceService(client, shared_coordinator)

    def get_oldest_transaction(self) -> TransactionRecord | None:
        """Đọc transaction cũ nhất; trả None khi Return Code 125 (hết danh sách)."""
        with self.coordinator.operation("get_oldest_transaction"):
            return self._get_oldest_transaction_locked()

    def _get_oldest_transaction_locked(self) -> TransactionRecord | None:
        self.ensure_connected()
        response = self.client.send_command(bytes((MSG_GET_TRANSACTION,)))
        if response.payload and response.payload[0] == RC_END_OF_TRANSACTION_LIST:
            return None
        return self.parse_oldest_transaction_payload(response.payload)

    def read_oldest_transaction_response(self) -> tuple[int, TransactionRecord | None]:
        """Single 0x2A read preserving the raw RC for a guarded API."""
        with self.coordinator.operation("read_oldest_transaction_response"):
            self.ensure_connected()
            payload = self.client.send_command(bytes((MSG_GET_TRANSACTION,))).payload
            if not payload:
                raise InvalidDeviceResponseError("Get Transaction response không có Return Code")
            rc = payload[0]
            if rc != 0:
                return rc, None
            return rc, self.parse_oldest_transaction_payload(payload)

    @classmethod
    def parse_oldest_transaction_payload(cls, payload: bytes) -> TransactionRecord:
        if not payload:
            raise InvalidDeviceResponseError("Get Transaction response không có Return Code")
        rc = payload[0]
        if rc == RC_END_OF_TRANSACTION_LIST:
            raise InvalidDeviceResponseError("Get Transaction returned non-success Return Code")
        if rc != 0:
            raise InvalidDeviceResponseError(f"Get Transaction trả Return Code {rc}")
        if len(payload) < cls.MIN_TRANSACTION_PAYLOAD_LENGTH:
            raise InvalidDeviceResponseError(
                "Transaction response quá ngắn: cần ít nhất 47 byte (0x2F) theo LCP Revision L, "
                f"nhận {len(payload)}"
            )

        temperature = struct.unpack_from(">f", payload, 1)[0]
        customer_id = struct.unpack_from(">I", payload, 5)[0]
        sale_number = struct.unpack_from(">i", payload, 9)[0]
        gross_raw = struct.unpack_from(">i", payload, 13)[0]
        net_raw = struct.unpack_from(">i", payload, 17)[0]
        status = struct.unpack_from(">H", payload, 21)[0]
        compensation_type = payload[23]
        date_format = payload[24]
        decimals = payload[25]
        product = payload[26]
        quantity_units = payload[27]
        temperature_scale = payload[28]
        date_time = payload[0x1D:0x1D + 0x12].split(b"\x00", 1)[0].decode("ascii", errors="replace")
        scale = Decimal(10) ** decimals

        return TransactionRecord(
            temperature=temperature,
            customer_id=customer_id,
            sale_number=sale_number,
            gross_raw=gross_raw,
            net_raw=net_raw,
            status=status,
            compensation_type=compensation_type,
            date_format=date_format,
            decimals=decimals,
            product=product,
            quantity_units=quantity_units,
            temperature_scale=temperature_scale,
            date_time=date_time,
            gross_volume=Decimal(gross_raw) / scale,
            net_volume=Decimal(net_raw) / scale,
            raw_payload=payload,
        )

    def get_last_delivery_details(self) -> LastDeliveryDetails:
        """Đọc các field mô tả lần giao hàng gần nhất.

        Field 0/22/89/90 nằm trong vùng field 1 byte nên dùng Get Field Data
        (0x20). Field 262/263 dùng Get Extended Field Data (0x40). Các giá trị
        VOLUME được scale theo Field 39, không giả định cố định hai chữ số.
        """
        with self.coordinator.operation("get_last_delivery_details"):
            self.ensure_connected()
            decimals = self.device_service.get_volume_decimals()
            scale = Decimal(10) ** decimals
            sale_raw = self.device_service.get_field(FIELD_SALE_NUMBER).raw
            if len(sale_raw) != 4:
                raise InvalidDeviceResponseError("Field 22 phải là signed 32-bit Sale Number")
            sale_number = struct.unpack(">i", sale_raw)[0]
            product_raw = self.device_service.get_field(FIELD_PRODUCT_NUMBER).raw
            if len(product_raw) != 1:
                raise InvalidDeviceResponseError("Field 0 phải là một byte Product Number")
            start_raw = self.device_service.get_field(FIELD_DELIVERY_START).raw
            finish_raw = self.device_service.get_field(FIELD_DELIVERY_FINISH).raw
            start_time = start_raw.split(b"\x00", 1)[0].decode("ascii", errors="replace") or None
            finish_time = finish_raw.split(b"\x00", 1)[0].decode("ascii", errors="replace") or None
            gross_raw_bytes = self.device_service.get_extended_field(FIELD_LAST_GROSS_QUANTITY).raw
            net_raw_bytes = self.device_service.get_extended_field(FIELD_LAST_NET_QUANTITY).raw
            if len(gross_raw_bytes) != 4 or len(net_raw_bytes) != 4:
                raise InvalidDeviceResponseError("Field 262/263 phải là signed 32-bit VOLUME")
            gross_raw = struct.unpack(">i", gross_raw_bytes)[0]
            net_raw = struct.unpack(">i", net_raw_bytes)[0]
            return LastDeliveryDetails(
                sale_number=sale_number,
                product_number=product_raw[0],
                start_time=start_time,
                finish_time=finish_time,
                gross_quantity=Decimal(gross_raw) / scale if gross_raw is not None else None,
                net_quantity=Decimal(net_raw) / scale if net_raw is not None else None,
            )

    def get_last_delivery_summary(self) -> dict[str, object]:
        """Read documented last-delivery fields without consuming transaction records."""
        with self.coordinator.operation("get_last_delivery_summary"):
            self.ensure_connected()
            warnings: list[dict[str, object]] = []

            def read_raw(
                field_number: int,
                width: int | None,
                *,
                extended: bool = False,
            ) -> bytes | None:
                try:
                    value = (
                        self.device_service.get_extended_field(field_number)
                        if extended else self.device_service.get_field(field_number)
                    )
                except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
                    warnings.append({
                        "sourceField": field_number,
                        "status": "ERROR",
                        "message": str(exc),
                    })
                    return None
                if width is not None and len(value.raw) != width:
                    message = f"Field {field_number} expected {width} bytes, received {len(value.raw)}"
                    warnings.append({
                        "sourceField": field_number,
                        "status": "ERROR",
                        "message": message,
                    })
                    return None
                return value.raw

            def unavailable(field_number: int, data_type: str, reason: str) -> dict[str, object]:
                return {
                    "value": None,
                    "displayValue": "UNKNOWN",
                    "sourceField": field_number,
                    "dataType": data_type,
                    "status": "UNKNOWN",
                    "reason": reason,
                }

            def volume(
                field_number: int,
                decimals: int | None,
                unit: str | None,
                *,
                extended: bool = False,
                unit_unknown_reason: str | None = None,
            ) -> dict[str, object]:
                raw = read_raw(field_number, 4, extended=extended)
                if raw is None:
                    return unavailable(field_number, "VOLUME", "Field data is unavailable or malformed.")
                raw_value = struct.unpack(">i", raw)[0]
                if decimals is None:
                    return {
                        **unavailable(field_number, "VOLUME", "Field 39 volume scale is unavailable."),
                        "rawValue": raw_value,
                        "rawHex": raw.hex(" "),
                    }
                value = Decimal(raw_value).scaleb(-decimals)
                status = "OK" if unit is not None and unit_unknown_reason is None else "UNKNOWN"
                if unit is None:
                    display = f"{value:.{decimals}f} (unit UNKNOWN)"
                elif unit_unknown_reason:
                    display = f"{value:.{decimals}f} {unit} (time base UNKNOWN)"
                else:
                    display = f"{value:.{decimals}f} {unit}"
                result: dict[str, object] = {
                    "value": value,
                    "displayValue": display,
                    "sourceField": field_number,
                    "dataType": "VOLUME",
                    "widthBytes": 4,
                    "unit": unit,
                    "decimalPlaces": decimals,
                    "decimalPlacesSourceField": 39,
                    "rawValue": raw_value,
                    "rawHex": raw.hex(" "),
                    "status": status,
                }
                if unit_unknown_reason:
                    result["reason"] = unit_unknown_reason
                return result

            try:
                decimals = self.device_service.get_volume_decimals()
            except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
                decimals = None
                warnings.append({
                    "sourceField": 39,
                    "status": "ERROR",
                    "message": str(exc),
                })

            quantity_raw = read_raw(38, 1)
            quantity_unit = QUANTITY_UNITS.get(quantity_raw[0]) if quantity_raw is not None else None
            temperature_raw = read_raw(35, 1)
            temperature_unit = (
                TEMPERATURE_UNITS.get(temperature_raw[0])
                if temperature_raw is not None else None
            )
            flow_base_raw = read_raw(128, 1)
            if quantity_unit is None:
                warnings.append({
                    "sourceField": 38,
                    "status": "UNKNOWN",
                    "message": "Quantity unit could not be resolved from LCP List 4.",
                })
            if temperature_unit is None:
                warnings.append({
                    "sourceField": 35,
                    "status": "UNKNOWN",
                    "message": "Temperature unit could not be resolved from LCP List 10.",
                })
            flow_unit_reason = (
                "Field 128 uses LCP List 54; its value-to-time-base mapping is not confirmed."
            )

            sale_raw = read_raw(FIELD_SALE_NUMBER, 4)
            product_number_raw = read_raw(FIELD_PRODUCT_NUMBER, 1)
            start_raw = read_raw(FIELD_DELIVERY_START, None)
            finish_raw = read_raw(FIELD_DELIVERY_FINISH, None)
            product_code_raw = read_raw(1, None)
            product_descriptor_raw = read_raw(11, None)
            average_temperature_raw = read_raw(129, 4)

            def text_field(field_number: int, raw: bytes | None) -> dict[str, object]:
                if raw is None:
                    return unavailable(field_number, "AZ", "Field data is unavailable or malformed.")
                text = raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()
                if not text:
                    return unavailable(field_number, "AZ", "Field is empty.")
                return {
                    "value": text,
                    "displayValue": text,
                    "sourceField": field_number,
                    "dataType": "AZ",
                    "status": "OK",
                }

            def integer_field(field_number: int, raw: bytes | None, *, signed: bool) -> dict[str, object]:
                if raw is None:
                    return unavailable(field_number, "SL" if signed else "UB", "Field data is unavailable or malformed.")
                value = int.from_bytes(raw, "big", signed=signed)
                return {
                    "value": value,
                    "displayValue": str(value),
                    "sourceField": field_number,
                    "dataType": "SL" if signed else "UB",
                    "status": "OK",
                }

            def time_field(field_number: int, raw: bytes | None) -> dict[str, object]:
                result = text_field(field_number, raw)
                result["dataType"] = "AZ"
                return result

            product_name_reason = "LCP Revision L has no confirmed Product Name field for LCR.iQ."
            product_name = unavailable(None, "UNKNOWN", product_name_reason)
            product_name["displayValue"] = "UNKNOWN (not documented)"

            product_number = unavailable(0, "LIST", "Product Number field is unavailable.")
            if product_number_raw is not None:
                product_index = product_number_raw[0]
                if 0 <= product_index <= 15:
                    product_number = {
                        "value": product_index + 1,
                        "displayValue": str(product_index + 1),
                        "sourceField": 0,
                        "dataType": "LIST",
                        "rawValue": product_index,
                        "status": "OK",
                        "reason": "Field 0 is the currently active product, not a confirmed historical product number.",
                    }
                else:
                    product_number = unavailable(0, "LIST", "Field 0 value is outside the documented product range.")
                    product_number["rawValue"] = product_index

            average_temperature: dict[str, object]
            if average_temperature_raw is None:
                average_temperature = unavailable(129, "SFLOAT+1", "Field data is unavailable or malformed.")
            else:
                value = struct.unpack(">f", average_temperature_raw)[0]
                if not math.isfinite(value):
                    average_temperature = unavailable(129, "SFLOAT+1", "Field 129 is not a finite float.")
                else:
                    average_temperature = {
                        "value": value,
                        "displayValue": f"{value:.1f} {temperature_unit}" if temperature_unit else f"{value:.1f} (unit UNKNOWN)",
                        "sourceField": 129,
                        "dataType": "SFLOAT+1",
                        "unit": temperature_unit,
                        "unitSourceField": 35,
                        "status": "OK" if temperature_unit else "UNKNOWN",
                    }

            gross_end_reading = volume(17, decimals, quantity_unit)
            gross_end_reading["status"] = "UNKNOWN"
            gross_end_reading["reason"] = (
                "Field 17 is the cumulative gross totalizer; its value is not confirmed as the "
                "end reading of the last completed delivery."
            )
            if flow_base_raw is None:
                average_flow_base = unavailable(128, "LIST+54", "Field data is unavailable or malformed.")
            else:
                average_flow_base = {
                    "value": None,
                    "displayValue": f"UNKNOWN (raw {flow_base_raw[0]})",
                    "sourceField": 128,
                    "dataType": "LIST+54",
                    "rawValue": flow_base_raw[0],
                    "status": "UNKNOWN",
                    "reason": flow_unit_reason,
                }

            warnings.extend([
                {
                    "sourceField": 17,
                    "status": "UNKNOWN",
                    "message": gross_end_reading["reason"],
                },
                {
                    "sourceField": 128,
                    "status": "UNKNOWN",
                    "message": flow_unit_reason,
                },
                {
                    "sourceField": None,
                    "status": "UNKNOWN",
                    "message": product_name_reason,
                },
                {
                    "sourceField": "product_metadata",
                    "status": "UNKNOWN",
                    "message": "Fields 0, 1 and 11 describe the active product; matching them to the historical delivery is unverified.",
                },
            ])

            return {
                "sale_number": integer_field(FIELD_SALE_NUMBER, sale_raw, signed=True),
                "product_number": product_number,
                "product_code": text_field(1, product_code_raw),
                "product_descriptor": text_field(11, product_descriptor_raw),
                "product_name": product_name,
                "start_time": time_field(FIELD_DELIVERY_START, start_raw),
                "end_time": time_field(FIELD_DELIVERY_FINISH, finish_raw),
                "gross_quantity": volume(FIELD_LAST_GROSS_QUANTITY, decimals, quantity_unit, extended=True),
                "gross_start_reading": volume(100, decimals, quantity_unit),
                "gross_end_reading": gross_end_reading,
                "average_flow_rate": volume(
                    126,
                    decimals,
                    quantity_unit,
                    unit_unknown_reason=flow_unit_reason,
                ),
                "average_flow_base": average_flow_base,
                "average_temperature": average_temperature,
                "warnings": warnings,
                "data_quality": "PARTIAL" if warnings else "GOOD",
            }

    def acknowledge_oldest_transaction(self, expected_sale_number: int) -> TransactionAcknowledgement:
        """Xóa transaction đầu hàng đợi chỉ khi sale number khớp xác nhận.

        Việc xóa là destructive và không tự xảy ra khi đọc history. Nếu response
        của lệnh Delete bị mất, service trả UNKNOWN và không gửi lại lệnh.
        """
        with self.coordinator.operation("acknowledge_oldest_transaction"):
            self.ensure_connected()
            current = self._get_oldest_transaction_locked()
            if current is None:
                return TransactionAcknowledgement(
                    False, expected_sale_number, None, "NOT_FOUND", "Không còn transaction trong thiết bị"
                )
            if current.sale_number != expected_sale_number:
                raise TransactionChangedError(
                    f"Transaction đầu hàng đợi đã thay đổi: mong đợi sale {expected_sale_number}, "
                    f"thiết bị đang trả sale {current.sale_number}"
                )

            try:
                response = self.client.send_command(bytes((MSG_DELETE_TRANSACTION,)))
            except CommandOutcomeUnknownError:
                return TransactionAcknowledgement(
                    False,
                    expected_sale_number,
                    None,
                    "UNKNOWN",
                    "Lệnh Delete đã gửi nhưng response bị mất; hãy đọc lại transaction trước khi quyết định",
                )

            rc = response.return_code
            if rc == 0:
                return TransactionAcknowledgement(
                    True, expected_sale_number, rc, "ACKNOWLEDGED", "Đã xóa transaction cũ nhất"
                )
            return TransactionAcknowledgement(
                False, expected_sale_number, rc, "REJECTED", f"Thiết bị từ chối Delete (RC={rc})"
            )

    def read_ticket(self, max_lines: int = 100) -> TicketDocument:
        """Đọc ticket bằng 0x2C rồi 0x2D cho đến dòng rỗng hoặc hết giới hạn.

        Response layout theo trang 21: `[rc][ticketText ASCIIZ]`. Byte nội dung
        bắt đầu tại offset 1, không phải offset 2.
        """
        if not 1 <= max_lines <= 500:
            raise ValueError("max_lines phải nằm trong khoảng 1..500")

        with self.coordinator.operation("read_ticket"):
            self.ensure_connected()
            first = self.client.send_command(bytes((MSG_GET_FIRST_TICKET_LINE,))).payload
            lines: list[str] = []
            self._append_ticket_line(first, lines, is_first=True)
            if not lines:
                return TicketDocument(lines=(), truncated=False)

            reached_end = False
            while len(lines) < max_lines:
                next_payload = self.client.send_command(bytes((MSG_GET_NEXT_TICKET_LINE,))).payload
                appended = self._append_ticket_line(next_payload, lines, is_first=False)
                if not appended:
                    reached_end = True
                    break
            return TicketDocument(lines=tuple(lines), truncated=not reached_end)

    @staticmethod
    def _append_ticket_line(payload: bytes, lines: list[str], *, is_first: bool) -> bool:
        if not payload:
            raise InvalidDeviceResponseError("Ticket response không có Return Code")
        if payload[0] != 0:
            if is_first:
                raise InvalidDeviceResponseError(f"Get First Ticket Line trả RC={payload[0]}")
            return False

        # Cắt từ byte sau RC và bỏ NUL terminator, giữ nguyên ký tự đầu tiên.
        line_bytes = payload[1:].split(b"\x00", 1)[0]
        line = line_bytes.decode("ascii", errors="replace").rstrip()
        if not line:
            return False
        lines.append(line)
        return True
