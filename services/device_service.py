"""Business service đọc thông tin nhận diện, trạng thái và field của thiết bị."""

from __future__ import annotations

import struct
from decimal import Decimal

from lcp.client import LCPClient

from ._base import BaseDeviceService
from .constants import (
    FIELD_DECIMALS,
    FIELD_FLOW_RATE,
    FIELD_GROSS_QUANTITY,
    FIELD_NET_QUANTITY,
    FIELD_PRODUCT_NUMBER,
    FIELD_TEMPERATURE,
    MSG_GET_DELIVERY_STATUS,
    MSG_GET_EXTENDED_FIELD,
    MSG_GET_LCR_IQ_FIELD_PARAMETERS,
    MSG_GET_MACHINE_STATUS,
    MSG_GET_PRODUCT_ID,
    MSG_GET_SECURITY_LEVEL,
    MSG_GET_VERSION,
    MSG_SET_FIELD_DATA,
    MSG_SET_EXTENDED_FIELD,
)
from .coordinator import DeviceOperationCoordinator
from .exceptions import DeviceCommandRejectedError, InvalidDeviceResponseError
from .models import (
    DeliveryStatus,
    DeviceIdentity,
    DeviceVersion,
    FieldValue,
    FieldParameterCatalog,
    MachineStatus,
)
from .volume_scaling import volume_decimal_places


class DeviceService(BaseDeviceService):
    """Cung cấp các thao tác đọc thiết bị ở mức nghiệp vụ.

    Tương tự một Spring Service chỉ làm việc với một gateway/repository, class
    này không tạo TCP socket mới. Nó dùng chung LCPClient do tầng composition
    khởi tạo và coordinator để không tranh chấp thiết bị với service khác.
    """

    def __init__(
        self,
        client: LCPClient,
        coordinator: DeviceOperationCoordinator | None = None,
    ) -> None:
        super().__init__(client, coordinator or DeviceOperationCoordinator())

    def get_product_identity(self) -> DeviceIdentity:
        """Đọc Product ID và tên/firmware string bằng Message 0x00."""
        with self.coordinator.operation("get_product_identity"):
            self.ensure_connected()
            response = self.client.send_command(bytes((MSG_GET_PRODUCT_ID,)))
            self.require_success(response, MSG_GET_PRODUCT_ID, "Get Product ID")
            payload = response.payload
            if len(payload) < 3:
                raise InvalidDeviceResponseError("Get Product ID response ngắn hơn cấu trúc tối thiểu")
            name = payload[2:].split(b"\x00", 1)[0].decode("ascii", errors="replace")
            return DeviceIdentity(product_id=payload[1], product_name=name)

    def get_version(self) -> DeviceVersion:
        """Đọc major/minor firmware version bằng Message 0x26."""
        with self.coordinator.operation("get_version"):
            self.ensure_connected()
            response = self.client.send_command(bytes((MSG_GET_VERSION,)))
            self.require_success(response, MSG_GET_VERSION, "Get Version Number")
            if len(response.payload) < 2:
                raise InvalidDeviceResponseError(
                    f"Get Version Number response quá ngắn, nhận {len(response.payload)} byte"
                )
            if len(response.payload) == 2:
                return DeviceVersion(major=response.payload[0], minor=response.payload[1])
            if len(response.payload) == 3:
                return DeviceVersion(major=response.payload[1], minor=response.payload[2])
            return DeviceVersion(major=response.payload[2], minor=response.payload[3])

    def get_security_level(self) -> int:
        """Đọc security level signed byte bằng Message 0x27."""
        with self.coordinator.operation("get_security_level"):
            self.ensure_connected()
            response = self.client.send_command(bytes((MSG_GET_SECURITY_LEVEL,)))
            self.require_success(response, MSG_GET_SECURITY_LEVEL, "Get Security Level")
            if len(response.payload) != 3:
                raise InvalidDeviceResponseError(
                    f"Get Security Level response phải dài 3 byte, nhận {len(response.payload)}"
                )
            return int.from_bytes(response.payload[2:3], "big", signed=True)

    def get_machine_status(self) -> MachineStatus:
        """Đọc printer status, delivery status và delivery code (Message 0x23)."""
        with self.coordinator.operation("get_machine_status"):
            self.ensure_connected()
            response = self.client.send_command(bytes((MSG_GET_MACHINE_STATUS,)))
            self.require_success(response, MSG_GET_MACHINE_STATUS, "Get Machine Status")
            if len(response.payload) != 7:
                raise InvalidDeviceResponseError(
                    f"Get Machine Status response phải dài 7 byte, nhận {len(response.payload)}"
                )
            rc, device_status, printer_status, delivery_status, delivery_code = struct.unpack(
                ">BBBHH", response.payload
            )
            return MachineStatus(rc, device_status, printer_status, delivery_status, delivery_code)

    def get_delivery_status(self) -> DeliveryStatus:
        """Đọc delivery status/code không kèm printer status (Message 0x28)."""
        with self.coordinator.operation("get_delivery_status"):
            return self._get_delivery_status_locked()

    def _get_delivery_status_locked(self) -> DeliveryStatus:
        self.ensure_connected()
        response = self.client.send_command(bytes((MSG_GET_DELIVERY_STATUS,)))
        self.require_success(response, MSG_GET_DELIVERY_STATUS, "Get Delivery Status")
        if len(response.payload) != 6:
            raise InvalidDeviceResponseError(
                f"Get Delivery Status response phải dài 6 byte, nhận {len(response.payload)}"
            )
        rc, device_status, delivery_status, delivery_code = struct.unpack(">BBHH", response.payload)
        return DeliveryStatus(rc, device_status, delivery_status, delivery_code)

    def get_field(self, field_number: int) -> FieldValue:
        """Đọc field 0..255 bằng Message 0x20."""
        if not 0 <= field_number <= 255:
            raise ValueError("field_number của Get Field Data phải nằm trong 0..255")
        with self.coordinator.operation(f"get_field_{field_number}"):
            return self._get_field_locked(field_number, extended=False)

    def get_extended_field(self, field_number: int) -> FieldValue:
        """Đọc field mở rộng bằng Message 0x40 và field number 16-bit BE."""
        if not 0 <= field_number <= 65535:
            raise ValueError("field_number phải nằm trong khoảng 0..65535")
        with self.coordinator.operation(f"get_extended_field_{field_number}"):
            return self._get_field_locked(field_number, extended=True)

    def set_field(self, field_number: int, value: bytes) -> FieldValue:
        """Ghi Field bằng LCP message 0x21 (Set Field Data)."""
        if not 0 <= field_number <= 255:
            raise ValueError("field_number của Set Field Data phải nằm trong 0..255")
        if not isinstance(value, bytes):
            raise TypeError("value phải là bytes")
        with self.coordinator.operation(f"set_field_{field_number}"):
            self.ensure_connected()
            request = bytes((MSG_SET_FIELD_DATA, field_number)) + value
            response = self.client.send_command(request)
            self.require_success(
                response,
                MSG_SET_FIELD_DATA,
                f"Set Field {field_number}",
            )
            if len(response.payload) < 2:
                raise InvalidDeviceResponseError("Set Field response thiếu Return Code/Device Status")
            return FieldValue(
                field_number=field_number,
                raw=value,
                return_code=response.payload[0],
                device_status=response.payload[1],
            )

    def set_product_number(self, product_id: int) -> FieldValue:
        """Chọn Product Number: table lưu 1..16, LCR.iQ Field 0 nhận 0..15."""
        if isinstance(product_id, bool) or not isinstance(product_id, int):
            raise ValueError("product_id phải là số nguyên")
        if not 1 <= product_id <= 16:
            raise ValueError("product_id phải nằm trong khoảng 1..16")
        field_value = product_id - 1
        # Đối xứng với lcp_console: LCP data là [0x21, 0x00, xx],
        # trong đó xx = product_id - 1.
        return self.set_field(FIELD_PRODUCT_NUMBER, bytes((field_value,)))

    def set_extended_field(self, field_number: int, value: bytes) -> FieldValue:
        """Ghi Extended Field bằng LCP message 0x41."""
        if not 0 <= field_number <= 65535:
            raise ValueError("field_number phải nằm trong khoảng 0..65535")
        if not isinstance(value, bytes):
            raise TypeError("value phải là bytes")
        with self.coordinator.operation(f"set_extended_field_{field_number}"):
            self.ensure_connected()
            request = bytes((MSG_SET_EXTENDED_FIELD,)) + struct.pack(">H", field_number) + value
            response = self.client.send_command(request)
            self.require_success(
                response,
                MSG_SET_EXTENDED_FIELD,
                f"Set Extended Field {field_number}",
            )
            if len(response.payload) < 2:
                raise InvalidDeviceResponseError(
                    "Set Extended Field response thiếu Return Code/Device Status"
                )
            return FieldValue(
                field_number=field_number,
                raw=value,
                return_code=response.payload[0],
                device_status=response.payload[1],
            )

    def _get_field_locked(self, field_number: int, *, extended: bool) -> FieldValue:
        self.ensure_connected()
        if extended:
            request = bytes((MSG_GET_EXTENDED_FIELD,)) + struct.pack(">H", field_number)
            response = self.client.send_command(request)
            message_id = MSG_GET_EXTENDED_FIELD
        else:
            request = bytes((0x20, field_number))
            response = self.client.send_command(request)
            message_id = 0x20
        self.require_success(response, message_id, f"Get Field {field_number}")
        if len(response.payload) < 2:
            raise InvalidDeviceResponseError("Get Field response thiếu Return Code/Device Status")
        return FieldValue(
            field_number=field_number,
            raw=response.payload[2:],
            return_code=response.payload[0],
            device_status=response.payload[1],
        )


    def get_lcr_iq_field_parameter_block(self, parameter: int, block: int) -> bytes:
        """Read one 0x7A metadata block (read-only).

        parameter: 0=field type, 1=field width, 2=edit security level.
        The device controls block size; callers must not assume a fixed count.
        """
        if parameter not in (0, 1, 2):
            raise ValueError("parameter phải là 0 (type), 1 (width) hoặc 2 (security)")
        if not 0 <= block <= 255:
            raise ValueError("block phải nằm trong 0..255")
        with self.coordinator.operation(f"field_parameters_{parameter}_{block}"):
            self.ensure_connected()
            request = bytes((MSG_GET_LCR_IQ_FIELD_PARAMETERS, parameter, block))
            response = self.client.send_command(request)
            self.require_success(response, MSG_GET_LCR_IQ_FIELD_PARAMETERS, "Get LCR.iQ Field Parameters")
            if len(response.payload) < 2:
                raise InvalidDeviceResponseError("0x7A response thiếu Return Code/Device Status")
            return bytes(response.payload[2:])

    def discover_lcr_iq_field_parameters(self, *, max_blocks: int = 256) -> FieldParameterCatalog:
        """Discover 0x7A metadata without hardcoding field count or block size.

        Each parameter stream is read block-by-block until the device returns
        an empty data block. A 256-block guard prevents unbounded polling.
        Devices/firmware that do not implement 0x7A will raise a protocol error.
        """
        if not 1 <= max_blocks <= 256:
            raise ValueError("max_blocks phải nằm trong 1..256")
        streams: list[tuple[int, ...]] = []
        max_blocks_read = 0
        for parameter in (0, 1, 2):
            values = bytearray()
            for block in range(max_blocks):
                chunk = self.get_lcr_iq_field_parameter_block(parameter, block)
                max_blocks_read = max(max_blocks_read, block + 1)
                if not chunk:
                    break
                values.extend(chunk)
            else:
                raise InvalidDeviceResponseError("0x7A vượt giới hạn block an toàn; catalog chưa hoàn chỉnh")
            streams.append(tuple(values))
        catalog = FieldParameterCatalog(streams[0], streams[1], streams[2], max_blocks_read)
        if not catalog.complete:
            raise InvalidDeviceResponseError("0x7A trả về số metadata không đồng nhất giữa type/width/security")
        return catalog

    def get_volume_decimals(self) -> int:
        """Đọc Field 39 và trả số chữ số thập phân theo LCP List 14.

        Field 39 chứa chỉ số enum, không phải trực tiếp số chữ số thập phân:
        0 -> 2, 1 -> 1, 2 -> 0. Giá trị chưa định nghĩa bị từ chối.
        """
        field_value = self.get_field(FIELD_DECIMALS)
        if len(field_value.raw) != 1:
            raise InvalidDeviceResponseError(
                f"Field 39 cần 1 byte, nhận {len(field_value.raw)} byte"
            )
        raw_list_value = field_value.raw[0]
        decimal_places = volume_decimal_places(raw_list_value)
        if decimal_places is None:
            raise InvalidDeviceResponseError(
                f"Field 39 trả List 14 value không xác định: {raw_list_value}"
            )
        return decimal_places

    def get_measurements(self) -> dict[str, object]:
        """Đọc flow, gross, net, temperature và delivery status cho snapshot.

        Raw VOLUME integer được đổi sang Decimal dựa trên Field 39; không dùng
        hệ số 100 cố định. Field 7 được giải mã IEEE-754 float theo tài liệu.
        """
        with self.coordinator.operation("get_measurements"):
            decimals = self.get_volume_decimals()
            scale = Decimal(10) ** decimals
            flow_raw = self._read_signed_field_locked(FIELD_FLOW_RATE)
            gross_raw = self._read_signed_field_locked(FIELD_GROSS_QUANTITY)
            net_raw = self._read_signed_field_locked(FIELD_NET_QUANTITY)
            temperature_error = None
            try:
                temp_raw = self._get_field_locked(FIELD_TEMPERATURE, extended=False).raw
            except DeviceCommandRejectedError as exc:
                # LCP Return Code 67 (0x43) is documented as an invalid value
                # for Field 57. Preserve that diagnostic while allowing the
                # remaining read-only measurements/status to be collected.
                if exc.return_code != 67:
                    raise
                temp_raw = None
                temperature_error = {
                    "field_number": FIELD_TEMPERATURE,
                    "related_field_number": 57,
                    "return_code": exc.return_code,
                    "return_code_hex": "0x43",
                    "message": str(exc),
                    "diagnostics": exc.diagnostics,
                }
            if temp_raw is not None and len(temp_raw) != 4:
                raise InvalidDeviceResponseError("Field 7 phải chứa IEEE-754 float 4 byte")
            temperature = struct.unpack(">f", temp_raw)[0] if temp_raw is not None else None
            status = self._get_delivery_status_locked()
            measurements: dict[str, object] = {
                "flow_rate": Decimal(flow_raw) / scale if flow_raw is not None else None,
                "gross_volume": Decimal(gross_raw) / scale if gross_raw is not None else None,
                "net_volume": Decimal(net_raw) / scale if net_raw is not None else None,
                "temperature": temperature,
                "volume_decimals": decimals,
                "delivery_status": status,
                "measurement_warnings": [],
            }
            if temperature_error is not None:
                measurements["measurement_warnings"] = [temperature_error]
            return measurements

    def _read_signed_field_locked(self, field_number: int) -> int | None:
        value = self._get_field_locked(field_number, extended=False)
        if len(value.raw) != 4:
            raise InvalidDeviceResponseError(f"Field {field_number} phải là signed 32-bit VOLUME")
        return struct.unpack(">i", value.raw)[0]
