"""Các exception dùng chung cho tầng giao tiếp LCP/TCP."""

from __future__ import annotations


class LCPError(Exception):
    """Lỗi cơ sở của tầng giao tiếp LCP."""


class ProtocolError(LCPError):
    """Frame LCP không hợp lệ hoặc không tuân thủ cấu trúc giao thức."""


class FrameChecksumError(ProtocolError):
    """CRC trong frame nhận được không khớp với CRC tính lại."""


class FrameTooLargeError(ProtocolError):
    """Frame vượt giới hạn kích thước được tài liệu LCP quy định."""


class ResponseValidationError(ProtocolError):
    """Response không đúng địa chỉ, loại message hoặc sequence ID mong đợi."""


class LCPConnectionError(LCPError):
    """Không thể thiết lập hoặc duy trì TCP connection tới thiết bị."""


class LCPTimeoutError(LCPConnectionError):
    """TCP read hoặc connect hết thời gian chờ."""


class ConnectionClosedError(LCPConnectionError):
    """Thiết bị đóng kết nối TCP trong khi client đang chờ dữ liệu."""


class CommandOutcomeUnknownError(LCPError):
    """Đã bắt đầu gửi command nhưng không xác định được thiết bị đã thực thi hay chưa.

    Không tự động gửi lại command khi gặp exception này. Hãy kết nối lại và đọc
    trạng thái thực tế của thiết bị trước khi quyết định hành động tiếp theo.
    """


class PendingRequestError(LCPError):
    """Không cho gửi command mới khi request delayed trước đó chưa được xử lý."""


class DeviceResponseError(LCPError):
    """Response có cờ lỗi do slave đặt trong status byte."""

    def __init__(self, message: str, response: object) -> None:
        super().__init__(message)
        self.response = response


class DeviceBusyError(DeviceResponseError):
    """Thiết bị báo đang bận và sẽ xử lý request sau."""


class RequestAbortedError(DeviceResponseError):
    """Thiết bị báo request delayed đã bị hủy."""


class NoRequestActiveError(DeviceResponseError):
    """Thiết bị báo không có delayed request đang hoạt động."""


class BufferOverrunError(DeviceResponseError):
    """Receive buffer của thiết bị không đủ chứa message."""


class CommandNotSupportedError(DeviceResponseError):
    """Thiết bị không hỗ trợ command được gửi."""
