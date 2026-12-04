"""TCP client dành cho LCR.iQ, sử dụng LCP frame parser ở tầng protocol."""

from __future__ import annotations

import socket
import threading
from collections import deque
from dataclasses import dataclass

from .exceptions import (
    BufferOverrunError,
    CommandNotSupportedError,
    CommandOutcomeUnknownError,
    ConnectionClosedError,
    DeviceBusyError,
    LCPConnectionError,
    LCPTimeoutError,
    NoRequestActiveError,
    PendingRequestError,
    RequestAbortedError,
    ResponseValidationError,
)
from .protocol import LCPFrame, build_lcp_message
from .stream_parser import LCPStreamParser


@dataclass(frozen=True, slots=True)
class LCPResponse:
    """Kết quả một LCP response đã vượt qua kiểm tra frame và địa chỉ."""

    frame: LCPFrame

    @property
    def payload(self) -> bytes:
        """Payload của response, gồm Return Code nếu message định nghĩa RC."""
        return self.frame.data

    @property
    def return_code(self) -> int | None:
        """Byte đầu tiên của payload; không phải mọi response đều có RC."""
        return self.payload[0] if self.payload else None

    @property
    def device_status(self) -> int | None:
        """Byte thứ hai của payload nếu message có Device Status."""
        return self.payload[1] if len(self.payload) >= 2 else None


class LCPClient:
    """Quản lý một TCP connection và tuần tự hóa các command LCP.

    Không tự retry command khi mất response. Trong trường hợp đó, trạng thái
    thực thi của thiết bị có thể không xác định và cần được reconcile bằng cách
    đọc trạng thái thiết bị sau khi kết nối lại.
    """

    def __init__(
        self,
        host: str,
        port: int,
        to_node: int = 250,
        from_node: int = 254,
        connect_timeout: float = 3.0,
        read_timeout: float = 2.0,
        recv_size: int = 4096,
    ) -> None:
        if not host:
            raise ValueError("host không được để trống")
        if not 1 <= port <= 65535:
            raise ValueError("port phải nằm trong khoảng 1..65535")
        if connect_timeout <= 0 or read_timeout <= 0:
            raise ValueError("timeout phải lớn hơn 0")
        if recv_size <= 0:
            raise ValueError("recv_size phải lớn hơn 0")
        if not 0 <= to_node <= 255 or not 1 <= from_node <= 255:
            raise ValueError("Địa chỉ node không hợp lệ theo LCP")

        self.host = host
        self.port = port
        self.to_node = to_node
        self.from_node = from_node
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.recv_size = recv_size

        self._socket: socket.socket | None = None
        self._sequence_bit = 0
        self._synchronized = False
        self._pending_delayed_request = False
        self._parser = LCPStreamParser()
        self._received_frames: deque[LCPFrame] = deque()
        self._exchange_sequence = 0
        self._exchanges: deque[dict[str, object]] = deque(maxlen=100)

        # Giữ lock xuyên suốt send + receive để response không bị thread khác
        # lấy nhầm. Lock này bảo vệ command ở mức packet; business operation
        # lock sẽ được bổ sung ở service layer trong Phase 4.
        self._command_lock = threading.RLock()

    @property
    def is_connected(self) -> bool:
        """Cho biết client đang giữ socket; không thay thế health-check thiết bị."""
        return self._socket is not None

    def connect(self) -> None:
        """Thiết lập TCP connection tới thiết bị.

        Raises:
            LCPTimeoutError: Khi không kết nối được trong connect_timeout.
            LCPConnectionError: Khi TCP connection thất bại.
        """
        with self._command_lock:
            if self._socket is not None:
                return
            sock: socket.socket | None = None
            try:
                sock = socket.create_connection(
                    (self.host, self.port), timeout=self.connect_timeout
                )
                sock.settimeout(self.read_timeout)
                self._socket = sock
                self._sequence_bit = 0
                self._synchronized = False
                self._pending_delayed_request = False
                self._parser.reset()
                self._received_frames.clear()
            except (socket.timeout, TimeoutError) as exc:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                raise LCPTimeoutError(
                    f"Timeout khi kết nối tới {self.host}:{self.port}"
                ) from exc
            except OSError as exc:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                raise LCPConnectionError(
                    f"Không thể kết nối tới {self.host}:{self.port}: {exc}"
                ) from exc

    def disconnect(self) -> None:
        """Đóng socket và xóa dữ liệu stream còn dang dở một cách an toàn."""
        with self._command_lock:
            self._close_socket()

    def _close_socket(self) -> None:
        sock = self._socket
        self._socket = None
        self._sequence_bit = 0
        self._synchronized = False
        self._pending_delayed_request = False
        self._parser.reset()
        self._received_frames.clear()
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def __enter__(self) -> "LCPClient":
        """Cho phép sử dụng client với `with`, tương tự try-with-resources."""
        self.connect()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.disconnect()

    def synchronize(self) -> LCPResponse:
        """Gửi message đồng bộ phiên: status bit 1 được bật đúng một lần."""
        return self.send_command(b"\x00", synchronize=True)

    def send_command(self, data: bytes, synchronize: bool = False) -> LCPResponse:
        """Gửi một LCP command và đợi đúng một response hợp lệ.

        Args:
            data: Payload LCP, byte đầu tiên thường là Message ID.
            synchronize: Bật synchronization bit cho lần đồng bộ phiên.

        Raises:
            CommandOutcomeUnknownError: Đã gửi/đang gửi nhưng không đọc được
                response đáng tin cậy. Không tự gửi lại command.
            DeviceBusyError: Thiết bị báo request đang được xử lý delayed.
            RequestAbortedError: Thiết bị báo request bị hủy.
            NoRequestActiveError: Không còn delayed request để kiểm tra.
            BufferOverrunError: Receive buffer thiết bị bị tràn.
            CommandNotSupportedError: Thiết bị không hỗ trợ command.
        """
        if not isinstance(data, bytes):
            raise TypeError("data phải có kiểu bytes")

        with self._command_lock:
            sock = self._socket
            if sock is None:
                raise LCPConnectionError("Chưa kết nối tới thiết bị")

            if self._pending_delayed_request and data not in (b"\x7D", b"\x7E"):
                raise PendingRequestError(
                    "Thiết bị còn request delayed; hãy gọi check_delayed_request() "
                    "hoặc abort_delayed_request() trước khi gửi command khác"
                )

            if synchronize:
                # Mỗi TCP session mới phải đồng bộ một lần. Theo tài liệu,
                # bit Message Identifier được lưu cùng với Synchronization.
                status = 0x02
            else:
                if not self._synchronized:
                    raise LCPConnectionError(
                        "Phiên LCP chưa đồng bộ; hãy gọi synchronize() trước"
                    )
                status = self._sequence_bit ^ 0x01

            # Build/validate trước khi đổi sequence để input sai không làm lệch ID.
            packet = build_lcp_message(
                self.to_node, self.from_node, status, data
            )

            # Sau khi bắt đầu sendall(), một lỗi có thể xảy ra sau khi một phần
            # packet đã tới thiết bị. Vì vậy không thể kết luận command chưa chạy.
            try:
                sock.sendall(packet)
                if synchronize:
                    self._sequence_bit = 0
                else:
                    self._sequence_bit = status & 0x01
            except OSError as exc:
                self._close_socket()
                raise CommandOutcomeUnknownError(
                    "Lỗi TCP khi gửi command; kết quả tại thiết bị chưa xác định"
                ) from exc

            try:
                frame = self._receive_frame(sock)
                self._validate_response(frame, expected_sequence=status & 0x01)
            except DeviceBusyError:
                self._pending_delayed_request = True
                raise
            except (RequestAbortedError, NoRequestActiveError):
                if data in (b"\x7D", b"\x7E"):
                    self._pending_delayed_request = False
                raise
            except (BufferOverrunError, CommandNotSupportedError):
                raise
            except (socket.timeout, TimeoutError) as exc:
                self._close_socket()
                raise CommandOutcomeUnknownError(
                    "Đã gửi command nhưng hết thời gian chờ response; "
                    "không được tự động gửi lại"
                ) from exc
            except Exception as exc:
                self._close_socket()
                raise CommandOutcomeUnknownError(
                    "Đã gửi command nhưng không nhận được response LCP hợp lệ; "
                    "cần đọc lại trạng thái thiết bị sau khi reconnect"
                ) from exc

            if synchronize:
                self._synchronized = True
            if data in (b"\x7D", b"\x7E"):
                self._pending_delayed_request = False
            response = LCPResponse(frame)
            self._exchange_sequence += 1
            self._exchanges.append({
                "sequence": self._exchange_sequence,
                "request_payload_hex": data.hex(" "),
                "request_message_id": data[0] if data else None,
                "request_frame_hex": packet.hex(" "),
                "response_frame_hex": frame.raw.hex(" "),
                "to_node": frame.to_node,
                "from_node": frame.from_node,
                "status_byte": frame.status.raw,
                "status_hex": f"0x{frame.status.raw:02X}",
                "message_id": frame.status.message_id,
                "message_identifier_bit": frame.status.message_id,
                "status_flags": {
                    "synchronization": frame.status.synchronization,
                    "busy": frame.status.busy,
                    "request_aborted": frame.status.request_aborted,
                    "no_request_active": frame.status.no_request_active,
                    "buffer_overrun": frame.status.buffer_overrun,
                    "not_supported": frame.status.not_supported,
                    "is_response": frame.status.is_response,
                },
                "status_flag_labels_vi": [
                    label for active, label in (
                        (frame.status.synchronization, "Đồng bộ phiên"),
                        (frame.status.busy, "Thiết bị đang bận"),
                        (frame.status.request_aborted, "Request đã bị hủy"),
                        (frame.status.no_request_active, "Không có request đang hoạt động"),
                        (frame.status.buffer_overrun, "Tràn bộ đệm"),
                        (frame.status.not_supported, "Message không được hỗ trợ"),
                        (frame.status.is_response, "Frame là response"),
                    ) if active
                ],
                "payload_hex": frame.data.hex(" "),
                "payload_length": len(frame.data),
                "return_code": response.return_code,
                "device_status": response.device_status,
                "crc": frame.crc,
                "crc_hex": f"0x{frame.crc:04X}",
                "crc_valid": True,
            })
            return response

    def get_exchanges(self, after_sequence: int = 0) -> list[dict[str, object]]:
        """Return bounded diagnostics for already validated LCP exchanges."""
        with self._command_lock:
            return [dict(item) for item in self._exchanges if int(item["sequence"]) > after_sequence]

    @property
    def exchange_sequence(self) -> int:
        with self._command_lock:
            return self._exchange_sequence

    @property
    def latest_exchange(self) -> dict[str, object] | None:
        with self._command_lock:
            return dict(self._exchanges[-1]) if self._exchanges else None

    def check_delayed_request(self) -> LCPResponse:
        """Yêu cầu thiết bị kiểm tra request delayed trước đó (Message ID 0x7D).

        Tài liệu trang 24 mô tả đây là cơ chế message-level tương thích ngược.
        Nếu request vẫn đang chạy, thiết bị có thể tiếp tục trả trạng thái busy.
        Không dùng method này để phát lại command gốc.
        """
        return self.send_command(b"\x7D")

    def abort_delayed_request(self) -> LCPResponse:
        """Yêu cầu hủy delayed request trước đó (Message ID 0x7E, trang 24)."""
        return self.send_command(b"\x7E")

    def _receive_frame(self, sock: socket.socket) -> LCPFrame:
        """Đọc TCP stream cho đến khi parser tạo được một frame đầy đủ."""
        while not self._received_frames:
            chunk = sock.recv(self.recv_size)
            if not chunk:
                raise ConnectionClosedError("Thiết bị đã đóng TCP connection")
            self._received_frames.extend(self._parser.feed(chunk))
        return self._received_frames.popleft()

    def _validate_response(self, frame: LCPFrame, expected_sequence: int) -> None:
        """Kiểm tra response address, message type, sequence và status flags."""
        if frame.to_node != self.from_node or frame.from_node != self.to_node:
            raise ResponseValidationError(
                "Sai địa chỉ response: "
                f"to={frame.to_node}, from={frame.from_node}; "
                f"mong đợi to={self.from_node}, from={self.to_node}"
            )

        if not frame.status.is_response:
            raise ResponseValidationError("Status bit 7 không chỉ ra response message")

        if frame.status.message_id != expected_sequence:
            raise ResponseValidationError(
                "Message Identifier không khớp: "
                f"nhận {frame.status.message_id}, mong đợi {expected_sequence}"
            )

        response = LCPResponse(frame)
        if frame.status.busy:
            raise DeviceBusyError("Thiết bị báo BUSY; request đang được xử lý delayed", response)
        if frame.status.request_aborted:
            raise RequestAbortedError("Thiết bị báo request đã bị abort", response)
        if frame.status.no_request_active:
            raise NoRequestActiveError("Thiết bị báo không có request delayed active", response)
        if frame.status.buffer_overrun:
            raise BufferOverrunError("Receive buffer của thiết bị bị overrun", response)
        if frame.status.not_supported:
            raise CommandNotSupportedError("Thiết bị không hỗ trợ command", response)
