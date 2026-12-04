"""Composition root nhỏ để khởi tạo các service dùng chung một LCP client."""

from __future__ import annotations

from lcp.client import LCPClient

from .coordinator import DeviceOperationCoordinator
from .delivery_service import DeliveryService
from .device_service import DeviceService
from .transaction_service import TransactionService


class LCRIntegrationServices:
    """Nhóm ba service nghiệp vụ cho cùng một thiết bị.

    Khởi tạo một lần sau khi tạo LCPClient; các service chia sẻ cùng coordinator
    để các command của một request không chen vào giữa nhau.
    """

    def __init__(
        self,
        client: LCPClient,
        *,
        verification_attempts: int = 5,
        verification_interval: float = 0.1,
    ) -> None:
        self.client = client
        self.coordinator = DeviceOperationCoordinator()
        self.device = DeviceService(client, self.coordinator)
        self.delivery = DeliveryService(
            client,
            self.device,
            self.coordinator,
            verification_attempts=verification_attempts,
            verification_interval=verification_interval,
        )
        self.transactions = TransactionService(client, self.coordinator, self.device)

    def connect(self) -> None:
        """Mở TCP và đồng bộ phiên LCP trước khi gọi service."""
        with self.coordinator.operation("connect"):
            self.client.connect()
            self.client.synchronize()

    def disconnect(self) -> None:
        """Đợi thao tác nghiệp vụ hiện tại hoàn tất rồi đóng TCP connection."""
        with self.coordinator.operation("disconnect"):
            self.client.disconnect()

    def check_delayed_request(self):
        """Hỏi trạng thái request BUSY trước đó bằng Message 0x7D.

        Nếu thiết bị vẫn BUSY, LCPClient raise DeviceBusyError. Đây là request
        kiểm tra, không phát lại command nghiệp vụ ban đầu.
        """
        with self.coordinator.operation("check_delayed_request"):
            return self.client.check_delayed_request()

    def abort_delayed_request(self):
        """Yêu cầu hủy delayed request bằng Message 0x7E."""
        with self.coordinator.operation("abort_delayed_request"):
            return self.client.abort_delayed_request()

    def __enter__(self) -> "LCRIntegrationServices":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.disconnect()
