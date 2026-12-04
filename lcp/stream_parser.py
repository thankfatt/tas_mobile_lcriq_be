"""Tách LCP frame từ TCP byte stream, xử lý partial read và nhiều frame."""

from __future__ import annotations

from .exceptions import FrameChecksumError, FrameTooLargeError, ProtocolError
from .protocol import (
    ESC_BYTE,
    MAX_FRAME_LENGTH,
    SYNC_BYTE,
    SYNC_HEADER,
    LCPFrame,
    LCPStatus,
    calculate_crc16,
)


def _decode_one_frame(buffer: bytearray) -> tuple[LCPFrame, int] | None:
    """Thử đọc một frame từ đầu buffer; trả None nếu stream chưa đủ dữ liệu."""
    body_decoded = bytearray()
    body_wire = bytearray()
    raw_index = 2  # Bỏ hai byte sync header.
    expected_decoded_length: int | None = None

    while raw_index < len(buffer):
        raw_value = buffer[raw_index]

        if raw_value == ESC_BYTE:
            # Hai byte của escape sequence phải cùng có mặt trong stream.
            if raw_index + 1 >= len(buffer):
                return None
            escaped_value = buffer[raw_index + 1]
            if escaped_value not in (ESC_BYTE, SYNC_BYTE):
                raise ProtocolError(
                    f"Escape sequence không hợp lệ: ESC 0x{escaped_value:02X}"
                )
            body_wire.extend((ESC_BYTE, escaped_value))
            body_decoded.append(escaped_value)
            raw_index += 2
        else:
            body_wire.append(raw_value)
            body_decoded.append(raw_value)
            raw_index += 1

        # Header đã unescape đủ 4 byte: to, from, status, len.
        if len(body_decoded) == 4:
            expected_decoded_length = 4 + body_decoded[3] + 2

        if expected_decoded_length is not None and len(body_decoded) == expected_decoded_length:
            header_and_data_length = expected_decoded_length - 2

            # CRC input là các byte trên đường truyền của header+data, bao gồm
            # ESC prefix. Dừng trước CRC low/high dù CRC cũng có thể được escape.
            wire_crc_input = bytearray()
            decoded_count = 0
            cursor = 0
            while decoded_count < header_and_data_length:
                value = body_wire[cursor]
                if value == ESC_BYTE:
                    wire_crc_input.extend(body_wire[cursor:cursor + 2])
                    cursor += 2
                else:
                    wire_crc_input.append(value)
                    cursor += 1
                decoded_count += 1

            received_crc = body_decoded[-2] | (body_decoded[-1] << 8)
            calculated_crc = calculate_crc16(bytes(wire_crc_input))
            raw_frame = bytes(buffer[:raw_index])
            if calculated_crc != received_crc:
                raise FrameChecksumError(
                    f"CRC không khớp: nhận 0x{received_crc:04X}, "
                    f"tính được 0x{calculated_crc:04X}"
                )

            data_end = 4 + body_decoded[3]
            return LCPFrame(
                to_node=body_decoded[0],
                from_node=body_decoded[1],
                status=LCPStatus(body_decoded[2]),
                data=bytes(body_decoded[4:data_end]),
                crc=received_crc,
                raw=raw_frame,
            ), raw_index

        if raw_index > MAX_FRAME_LENGTH:
            raise FrameTooLargeError("Frame không kết thúc trong giới hạn 523 byte")

    return None


class LCPStreamParser:
    """Parser tăng dần cho LCP stream.

    TCP không bảo đảm một lần `recv()` tương ứng một LCP message. Parser dò
    `~~`, unescape từng byte, đọc trường length và chỉ trả frame khi đã nhận đủ
    header, payload và hai byte CRC.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()

    @property
    def buffered_bytes(self) -> int:
        """Số byte còn giữ lại để chờ các lần nhận TCP tiếp theo."""
        return len(self._buffer)

    def reset(self) -> None:
        """Xóa fragment dang dở khi TCP connection kết thúc."""
        self._buffer.clear()

    def feed(self, chunk: bytes) -> list[LCPFrame]:
        """Nhận thêm một chunk bytes và trả về tất cả frame hoàn chỉnh."""
        if not isinstance(chunk, bytes):
            raise TypeError("chunk phải có kiểu bytes")
        self._buffer.extend(chunk)
        frames: list[LCPFrame] = []

        while True:
            sync_index = self._buffer.find(SYNC_HEADER)
            if sync_index < 0:
                # Giữ '~' cuối cùng để ghép với byte kế tiếp thành '~~'.
                keep_last_tilde = bool(self._buffer and self._buffer[-1] == SYNC_BYTE)
                self._buffer[:] = b"~" if keep_last_tilde else b""
                break

            if sync_index > 0:
                del self._buffer[:sync_index]

            parsed = _decode_one_frame(self._buffer)
            if parsed is None:
                break

            frame, consumed = parsed
            frames.append(frame)
            del self._buffer[:consumed]

        return frames
