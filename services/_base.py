"""Hàm hỗ trợ dùng chung giữa các service."""

from __future__ import annotations

from lcp.client import LCPClient, LCPResponse

from .coordinator import DeviceOperationCoordinator
from .exceptions import DeviceCommandRejectedError, DeviceNotConnectedError


class BaseDeviceService:
    """Lưu tham chiếu LCPClient và coordinator dùng chung."""

    def __init__(self, client: LCPClient, coordinator: DeviceOperationCoordinator) -> None:
        self.client = client
        self.coordinator = coordinator

    def ensure_connected(self) -> None:
        """Kiểm tra socket hiện tại đã được mở hay chưa."""
        if not self.client.is_connected:
            raise DeviceNotConnectedError("Chưa kết nối tới thiết bị LCR.iQ")

    def require_success(self, response: LCPResponse, message_id: int, operation: str) -> None:
        """Kiểm tra Return Code đầu payload theo message definition."""
        rc = response.return_code
        if rc is None:
            raise DeviceCommandRejectedError(message_id, -1, f"{operation}: response không có Return Code", self.client.latest_exchange)
        if rc != 0:
            raise DeviceCommandRejectedError(
                message_id,
                rc,
                f"{operation} thất bại: Return Code {rc} (0x{rc:02X})",
                self.client.latest_exchange,
            )
