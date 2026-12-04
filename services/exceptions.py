"""Exception nghiệp vụ nằm trên tầng TCP/LCP."""

from __future__ import annotations


class ServiceError(Exception):
    """Lỗi cơ sở của các business service."""


class DeviceNotConnectedError(ServiceError):
    """Service được gọi khi LCP client chưa có TCP connection."""


class DeviceAccessTimeoutError(ServiceError):
    """Không lấy được lượt truy cập thiết bị trong timeout cấu hình."""


class DeviceCommandRejectedError(ServiceError):
    """Thiết bị trả Return Code khác 0 cho command."""

    def __init__(self, message_id: int, return_code: int, message: str, diagnostics=None) -> None:
        super().__init__(message)
        self.message_id = message_id
        self.return_code = return_code
        self.diagnostics = diagnostics


class InvalidDeviceResponseError(ServiceError):
    """Payload hợp lệ ở tầng frame nhưng sai cấu trúc của message nghiệp vụ."""


class DeliveryPreconditionError(ServiceError):
    """Trạng thái thiết bị không đáp ứng điều kiện thực hiện delivery command."""


class TransactionChangedError(ServiceError):
    """Transaction đầu hàng đợi không còn khớp sale number đã xác nhận."""
