"""Business service kiểm tra điều kiện và điều khiển delivery."""

from __future__ import annotations

import struct
import time
from decimal import Decimal, InvalidOperation
from typing import Callable

from lcp.client import LCPClient, LCPResponse
from lcp.exceptions import CommandOutcomeUnknownError, DeviceBusyError

from ._base import BaseDeviceService
from .constants import (
    COMMAND_END,
    COMMAND_START,
    COMMAND_STOP,
    DEL_CODE_BEGIN_DELIVERY,
    DEL_CODE_DELIVERY_ACTIVE,
    DEL_CODE_NEW_DELIVERY_QUEUED,
    DEL_STATUS_END_REQUEST,
    RC_REQUEST_QUEUED,
    START_BLOCKING_STATUS_MASK,
    FIELD_GROSS_PRESET,
    FIELD_NET_PRESET,
    MSG_ISSUE_COMMAND,
    MSG_SET_FIELD_DATA,
)
from .coordinator import DeviceOperationCoordinator
from .device_service import DeviceService
from .exceptions import DeliveryPreconditionError, InvalidDeviceResponseError
from .models import DeliveryCommandResult, DeliveryStatus


class DeliveryService(BaseDeviceService):
    """Thực hiện Set Preset, Start, Pause và End Delivery.

    Một DeviceOperationCoordinator chung giữ khóa xuyên suốt toàn bộ nghiệp vụ.
    Không tự động retry command gây tác động lên thiết bị khi kết quả UNKNOWN.
    """

    def __init__(
        self,
        client: LCPClient,
        device_service: DeviceService,
        coordinator: DeviceOperationCoordinator,
        *,
        verification_attempts: int = 5,
        verification_interval: float = 0.1,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(client, coordinator)
        if verification_attempts < 1:
            raise ValueError("verification_attempts phải >= 1")
        if verification_interval < 0:
            raise ValueError("verification_interval không được âm")
        self.device_service = device_service
        self.verification_attempts = verification_attempts
        self.verification_interval = verification_interval
        self._sleep = sleep

    def set_preset(self, value: Decimal | int | float | str, field_number: int = FIELD_GROSS_PRESET) -> DeliveryCommandResult:
        """Ghi Gross/Net Preset vào Field 5 hoặc 6.

        `value` là đơn vị hiển thị. Service đọc Field 39 để chuyển sang raw
        signed 32-bit volume. Ví dụ decimals=2, giá trị 12.34 -> raw=1234.
        """
        if field_number not in (FIELD_GROSS_PRESET, FIELD_NET_PRESET):
            raise ValueError("field_number chỉ được là 5 (Gross) hoặc 6 (Net)")
        with self.coordinator.operation("set_preset"):
            self.ensure_connected()
            status = self.device_service.get_delivery_status()
            if status.delivery_active or status.beginning or status.queued:
                raise DeliveryPreconditionError("Không thể thay đổi preset khi delivery đang chạy/khởi động")
            raw_value, decimals = self._encode_volume(value)
            try:
                response = self._send_command_resolving_busy(
                    bytes((MSG_SET_FIELD_DATA, field_number)) + struct.pack(">i", raw_value)
                )
            except CommandOutcomeUnknownError as exc:
                return DeliveryCommandResult(
                    False, "UNKNOWN", "Không xác định được thiết bị đã ghi preset hay chưa",
                    raw_volume=raw_value, decimals=decimals, error=str(exc),
                )
            if response is None:
                return DeliveryCommandResult(
                    False, "QUEUED", "Thiết bị vẫn đang xử lý lệnh ghi preset; chưa gửi command tiếp theo",
                    raw_volume=raw_value, decimals=decimals,
                )
            rc = response.return_code
            if rc == 0:
                return DeliveryCommandResult(
                    True, "PRESET_SET", "Đã ghi preset thành công",
                    return_code=rc, raw_volume=raw_value, decimals=decimals,
                )
            return DeliveryCommandResult(
                False, "REJECTED", f"Thiết bị từ chối ghi preset (RC={rc})",
                return_code=rc, raw_volume=raw_value, decimals=decimals,
            )

    def start_delivery(
        self,
        preset_value: Decimal | int | float | str | None = None,
        preset_field: int = FIELD_GROSS_PRESET,
    ) -> DeliveryCommandResult:
        """Kiểm tra trạng thái, tùy chọn ghi preset, gửi Start và xác minh.

        Nếu preset_value là None, service không ghi đè preset hiện có. Khi
        response bị mất sau khi gửi Start, kết quả là UNKNOWN và tuyệt đối không
        gửi Start lần hai.
        """
        if preset_field not in (FIELD_GROSS_PRESET, FIELD_NET_PRESET):
            raise ValueError("preset_field chỉ được là 5 (Gross) hoặc 6 (Net)")

        with self.coordinator.operation("start_delivery"):
            self.ensure_connected()
            status = self.device_service.get_delivery_status()
            blocker = self._start_blocker(status)
            if blocker:
                return DeliveryCommandResult(False, "REJECTED", blocker)

            raw_value: int | None = None
            decimals: int | None = None
            if preset_value is not None:
                raw_value, decimals = self._encode_volume(preset_value)
                try:
                    preset_response = self._send_command_resolving_busy(
                        bytes((MSG_SET_FIELD_DATA, preset_field)) + struct.pack(">i", raw_value)
                    )
                except CommandOutcomeUnknownError as exc:
                    return DeliveryCommandResult(
                        False, "UNKNOWN", "Không xác định được thiết bị đã ghi preset hay chưa; chưa gửi Start",
                        raw_volume=raw_value, decimals=decimals, error=str(exc),
                    )
                if preset_response is None:
                    return DeliveryCommandResult(
                        False, "QUEUED", "Thiết bị vẫn đang xử lý lệnh ghi preset; chưa gửi Start",
                        raw_volume=raw_value, decimals=decimals,
                    )
                if preset_response.return_code != 0:
                    return DeliveryCommandResult(
                        False, "REJECTED", f"Thiết bị từ chối ghi preset (RC={preset_response.return_code})",
                        return_code=preset_response.return_code, raw_volume=raw_value, decimals=decimals,
                    )

            try:
                response = self._send_command_resolving_busy(bytes((MSG_ISSUE_COMMAND, COMMAND_START)))
            except CommandOutcomeUnknownError as exc:
                return DeliveryCommandResult(
                    False, "UNKNOWN", "Start đã được gửi nhưng không nhận được response đáng tin cậy; không gửi lại",
                    raw_volume=raw_value, decimals=decimals, error=str(exc),
                )

            if response is None:
                return DeliveryCommandResult(
                    False, "QUEUED", "Thiết bị vẫn đang xử lý Start; chưa thể đọc trạng thái tiếp theo",
                    raw_volume=raw_value, decimals=decimals,
                )
            rc = response.return_code
            if rc not in (0, RC_REQUEST_QUEUED):
                return DeliveryCommandResult(
                    False, "REJECTED", f"Thiết bị từ chối Start (RC={rc})",
                    return_code=rc, raw_volume=raw_value, decimals=decimals,
                )

            for attempt in range(self.verification_attempts):
                if attempt:
                    self._sleep(self.verification_interval)
                verified = self.device_service.get_delivery_status()
                if verified.delivery_active:
                    return DeliveryCommandResult(
                        True, "ACTIVE", "Đã xác nhận delivery đang ACTIVE",
                        return_code=rc, raw_volume=raw_value, decimals=decimals,
                    )
                if verified.queued:
                    last_state = "QUEUED"
                elif verified.beginning:
                    last_state = "BEGINNING"
                else:
                    last_state = "UNKNOWN"

            return DeliveryCommandResult(
                False, "UNKNOWN", f"Thiết bị đã nhận/đưa lệnh vào xử lý nhưng chưa xác nhận ACTIVE (trạng thái cuối: {last_state})",
                return_code=rc, raw_volume=raw_value, decimals=decimals,
            )

    def pause_delivery(self) -> DeliveryCommandResult:
        """Tạm dừng dòng chảy bằng Issue Command 0x24/0x01."""
        with self.coordinator.operation("pause_delivery"):
            self.ensure_connected()
            status = self.device_service.get_delivery_status()
            if not status.delivery_active:
                return DeliveryCommandResult(False, "REJECTED", "Không có delivery ACTIVE để pause")
            if status.is_paused or status.stop_requested:
                return DeliveryCommandResult(True, "PAUSED", "Delivery đã ở trạng thái tạm dừng")

            try:
                response = self._send_command_resolving_busy(bytes((MSG_ISSUE_COMMAND, COMMAND_STOP)))
            except CommandOutcomeUnknownError as exc:
                return DeliveryCommandResult(
                    False, "UNKNOWN", "Không xác định được thiết bị đã nhận lệnh Pause hay chưa; không gửi lại",
                    error=str(exc),
                )
            if response is None:
                return DeliveryCommandResult(False, "QUEUED", "Thiết bị vẫn đang xử lý Pause; chưa thể xác minh trạng thái")
            rc = response.return_code
            if rc not in (0, RC_REQUEST_QUEUED):
                return DeliveryCommandResult(False, "REJECTED", f"Thiết bị từ chối Pause (RC={rc})", return_code=rc)

            for attempt in range(self.verification_attempts):
                if attempt:
                    self._sleep(self.verification_interval)
                verified = self.device_service.get_delivery_status()
                if verified.delivery_active and (verified.stop_requested or verified.is_paused):
                    return DeliveryCommandResult(True, "PAUSED", "Đã xác nhận delivery tạm dừng", return_code=rc)
            return DeliveryCommandResult(False, "UNKNOWN", "Chưa xác nhận được trạng thái Pause", return_code=rc)

    def stop_delivery(self) -> DeliveryCommandResult:
        """Tên gọi tương ứng API cũ; thực hiện Pause/Stop bằng command #1."""
        return self.pause_delivery()

    def end_delivery(self) -> DeliveryCommandResult:
        """Kết thúc delivery bằng Issue Command 0x24/0x02 và xác minh inactive."""
        with self.coordinator.operation("end_delivery"):
            self.ensure_connected()
            status = self.device_service.get_delivery_status()
            if not status.delivery_active:
                return DeliveryCommandResult(False, "REJECTED", "Không có delivery ACTIVE để kết thúc")

            try:
                response = self._send_command_resolving_busy(bytes((MSG_ISSUE_COMMAND, COMMAND_END)))
            except CommandOutcomeUnknownError as exc:
                return DeliveryCommandResult(
                    False, "UNKNOWN", "Không xác định được thiết bị đã nhận lệnh End hay chưa; không gửi lại",
                    error=str(exc),
                )
            if response is None:
                return DeliveryCommandResult(False, "QUEUED", "Thiết bị vẫn đang xử lý End; chưa thể xác minh trạng thái")
            rc = response.return_code
            if rc not in (0, RC_REQUEST_QUEUED):
                return DeliveryCommandResult(False, "REJECTED", f"Thiết bị từ chối End (RC={rc})", return_code=rc)

            for attempt in range(self.verification_attempts):
                if attempt:
                    self._sleep(self.verification_interval)
                verified = self.device_service.get_delivery_status()
                if not verified.delivery_active:
                    return DeliveryCommandResult(True, "COMPLETED", "Đã xác nhận delivery không còn ACTIVE", return_code=rc)
            return DeliveryCommandResult(False, "UNKNOWN", "Lệnh End được chấp nhận nhưng chưa xác nhận được delivery kết thúc", return_code=rc)

    def _send_command_resolving_busy(self, payload: bytes) -> LCPResponse | None:
        """Gửi command và dùng Message 0x7D chỉ để hỏi request delayed.

        Không phát lại payload nghiệp vụ. Nếu thiết bị vẫn BUSY sau số lần
        kiểm tra cấu hình, trả None để service giữ trạng thái QUEUED.
        """
        try:
            return self.client.send_command(payload)
        except DeviceBusyError:
            for _ in range(self.verification_attempts):
                self._sleep(self.verification_interval)
                try:
                    return self.client.check_delayed_request()
                except DeviceBusyError:
                    continue
            return None

    def _encode_volume(self, value: Decimal | int | float | str) -> tuple[int, int]:
        """Chuyển giá trị hiển thị thành signed 32-bit raw theo Field 39."""
        try:
            decimal_value = Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("preset value không phải số hợp lệ") from exc
        if not decimal_value.is_finite() or decimal_value < 0:
            raise ValueError("preset value phải là số hữu hạn không âm")
        decimals = self.device_service.get_volume_decimals()
        scaled = decimal_value * (Decimal(10) ** decimals)
        if scaled != scaled.to_integral_value():
            raise ValueError(f"Preset có nhiều hơn {decimals} chữ số thập phân theo Field 39")
        raw_value = int(scaled)
        if not -(2**31) <= raw_value <= 2**31 - 1:
            raise ValueError("Preset vượt phạm vi signed 32-bit của LCR VOLUME")
        return raw_value, decimals

    @staticmethod
    def _start_blocker(status: DeliveryStatus) -> str | None:
        """Áp dụng các điều kiện cản Start được tài liệu Revision L mô tả."""
        if status.ticket_pending:
            return "Không thể Start: đang có delivery ticket pending (Delivery Code 0x0001)"
        if status.delivery_active or status.beginning or status.queued:
            return "Không thể Start: thiết bị đang ACTIVE, BEGINNING hoặc QUEUED"
        if status.delivery_status & START_BLOCKING_STATUS_MASK:
            return (
                "Không thể Start: Delivery Status có lỗi/cảnh báo cản trở khởi động "
                f"(0x{status.delivery_status:04X})"
            )
        return None
