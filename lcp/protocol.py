"""Các hàm mã hóa/giải mã frame theo LCP Internal Messages Revision L.

Căn cứ triển khai CRC: code C mẫu trang 6-8 dùng seed 0x7E7E và cập nhật
CRC với cả byte ESC được chèn trước 0x1B hoặc 0x7E. Hai byte CRC không
tham gia phép tính CRC nhưng vẫn được escape khi truyền.
"""

from __future__ import annotations

from dataclasses import dataclass

from .exceptions import FrameTooLargeError, ProtocolError

SYNC_BYTE = 0x7E
ESC_BYTE = 0x1B
SYNC_HEADER = bytes((SYNC_BYTE, SYNC_BYTE))
CRC_INITIAL = 0x7E7E
CRC_POLYNOMIAL = 0x1021
MAX_DATA_LENGTH = 255
MAX_FRAME_LENGTH = 523


@dataclass(frozen=True, slots=True)
class LCPStatus:
    """Các cờ status byte được định nghĩa trong mục 1.2 của tài liệu LCP."""

    raw: int

    @property
    def message_id(self) -> int:
        return self.raw & 0x01

    @property
    def synchronization(self) -> bool:
        return bool(self.raw & 0x02)

    @property
    def busy(self) -> bool:
        return bool(self.raw & 0x04)

    @property
    def request_aborted(self) -> bool:
        return bool(self.raw & 0x08)

    @property
    def no_request_active(self) -> bool:
        return bool(self.raw & 0x10)

    @property
    def buffer_overrun(self) -> bool:
        return bool(self.raw & 0x20)

    @property
    def not_supported(self) -> bool:
        return bool(self.raw & 0x40)

    @property
    def is_response(self) -> bool:
        return bool(self.raw & 0x80)


@dataclass(frozen=True, slots=True)
class LCPFrame:
    """Một frame LCP đã được tách và kiểm tra CRC."""

    to_node: int
    from_node: int
    status: LCPStatus
    data: bytes
    crc: int
    raw: bytes


def _update_crc(crc: int, byte_value: int) -> int:
    """Cập nhật CRC theo thuật toán bit-by-bit trong ví dụ C của nhà sản xuất."""
    for bit_index in range(7, -1, -1):
        carry = bool(crc & 0x8000)
        crc = ((crc << 1) & 0xFFFF) | ((byte_value >> bit_index) & 0x01)
        if carry:
            crc ^= CRC_POLYNOMIAL
    return crc


def calculate_crc16(data: bytes, initial: int = CRC_INITIAL) -> int:
    """Tính CRC16 trên các byte được truyền vào, theo seed 0x7E7E mặc định."""
    if not 0 <= initial <= 0xFFFF:
        raise ValueError("initial phải nằm trong khoảng 0..65535")
    crc = initial
    for byte_value in data:
        crc = _update_crc(crc, byte_value)
    return crc


def escape_byte(byte_value: int) -> bytes:
    """Mã hóa một byte; thêm ESC trước ESC hoặc '~' theo tài liệu."""
    if not 0 <= byte_value <= 0xFF:
        raise ValueError("Giá trị byte phải nằm trong khoảng 0..255")
    if byte_value in (ESC_BYTE, SYNC_BYTE):
        return bytes((ESC_BYTE, byte_value))
    return bytes((byte_value,))


def unescape_bytes(raw_data: bytes) -> bytes:
    """Bỏ ESC sequence trong một đoạn dữ liệu đã có đủ byte.

    TCP stream đang nhận từng phần phải dùng LCPStreamParser để không làm mất
    ESC byte nằm ở cuối một lần recv.
    """
    decoded = bytearray()
    index = 0
    while index < len(raw_data):
        if raw_data[index] == ESC_BYTE:
            if index + 1 >= len(raw_data):
                raise ProtocolError("ESC byte bị thiếu byte theo sau")
            escaped_value = raw_data[index + 1]
            if escaped_value not in (ESC_BYTE, SYNC_BYTE):
                raise ProtocolError(
                    f"Escape sequence không hợp lệ: ESC 0x{escaped_value:02X}"
                )
            decoded.append(escaped_value)
            index += 2
        else:
            decoded.append(raw_data[index])
            index += 1
    return bytes(decoded)


def build_lcp_message(
    to_node: int,
    from_node: int,
    status: int,
    data: bytes,
) -> bytes:
    """Đóng gói command/response LCP thành bytes truyền trên TCP.

    CRC được tính trên header và data sau escape, đúng với LCPAppendByte ở
    trang 7. CRC low byte được truyền trước high byte.
    """
    if not 0 <= to_node <= 0xFF:
        raise ValueError("to_node phải nằm trong khoảng 0..255")
    if not 1 <= from_node <= 0xFF:
        raise ValueError("from_node phải nằm trong khoảng 1..255")
    if not 0 <= status <= 0xFF:
        raise ValueError("status phải nằm trong khoảng 0..255")
    if not isinstance(data, bytes):
        raise TypeError("data phải có kiểu bytes")
    if len(data) > MAX_DATA_LENGTH:
        raise ValueError(f"LCP data không được vượt quá {MAX_DATA_LENGTH} byte")

    original_body = bytes((to_node, from_node, status, len(data))) + data
    escaped_body = bytearray()
    crc = CRC_INITIAL

    for byte_value in original_body:
        encoded = escape_byte(byte_value)
        escaped_body.extend(encoded)
        # CRC tính cả byte ESC chèn thêm vào wire stream.
        for transmitted_byte in encoded:
            crc = _update_crc(crc, transmitted_byte)

    crc_bytes = bytes((crc & 0xFF, (crc >> 8) & 0xFF))
    escaped_crc = b"".join(escape_byte(value) for value in crc_bytes)
    frame = SYNC_HEADER + bytes(escaped_body) + escaped_crc

    if len(frame) > MAX_FRAME_LENGTH:
        raise FrameTooLargeError(
            f"Frame sau escape dài {len(frame)} byte, vượt giới hạn {MAX_FRAME_LENGTH}"
        )
    return frame


def parse_lcp_frame(raw_frame: bytes) -> LCPFrame:
    """Giải mã một frame đầy đủ và xác thực CRC.

    Import cục bộ tránh vòng import vì stream_parser sử dụng các kiểu frame
    và hàm CRC được định nghĩa trong module này.
    """
    if len(raw_frame) > MAX_FRAME_LENGTH:
        raise FrameTooLargeError("Frame vượt giới hạn 523 byte")
    if not raw_frame.startswith(SYNC_HEADER):
        raise ProtocolError("Không tìm thấy header đồng bộ ~~")

    from .stream_parser import LCPStreamParser

    parser = LCPStreamParser()
    frames = parser.feed(raw_frame)
    if len(frames) != 1 or parser.buffered_bytes or frames[0].raw != raw_frame:
        raise ProtocolError("Dữ liệu không tạo thành đúng một LCP frame hoàn chỉnh")
    return frames[0]
