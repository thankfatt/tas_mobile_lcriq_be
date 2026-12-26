import pytest

from lcp.exceptions import FrameChecksumError, FrameTooLargeError, ProtocolError
from lcp.protocol import (
    ESC_BYTE,
    SYNC_BYTE,
    build_lcp_message,
    calculate_crc16,
    parse_lcp_frame,
    unescape_bytes,
    LCPStatus,
)
from lcp.stream_parser import LCPStreamParser


def test_crc_calculation_is_deterministic():
    # Test vector nội bộ cho đúng thuật toán bit-by-bit và seed của code C mẫu.
    assert calculate_crc16(b"\xFA\xFE\x01\x01\x28") == 0x3755


def test_escape_and_crc_match_reference_c_example_algorithm():
    # Đối chiếu độc lập với thuật toán LCPAppendByte/LCPUpdateCRC trong code C
    # mẫu trang 6-8; CRC 0x00CD được truyền low byte trước.
    encoded = build_lcp_message(0xFA, 0xFE, 0x01, b"\x1b\x7e")
    assert encoded == bytes.fromhex("7e 7e fa fe 01 02 1b 1b 1b 7e cd 00")


def test_build_and_parse_plain_frame_round_trip():
    encoded = build_lcp_message(250, 254, 0x01, b"\x28")
    frame = parse_lcp_frame(encoded)

    assert frame.to_node == 250
    assert frame.from_node == 254
    assert frame.status.raw == 0x01
    assert frame.data == b"\x28"
    assert frame.raw == encoded


def test_set_field_product_payload_matches_lcp_console():
    product_id = 16
    field_value = product_id - 1

    payload = bytes((0x21, 0x00, field_value))
    encoded = build_lcp_message(250, 254, 0x01, payload)
    frame = parse_lcp_frame(encoded)

    assert payload == b"\x21\x00\x0f"
    assert frame.data == payload


def test_build_escapes_special_bytes_and_crc_still_validates():
    payload = bytes((0x00, ESC_BYTE, SYNC_BYTE, 0x7E, 0x1B, 0xFF))
    encoded = build_lcp_message(250, 254, 0x01, payload)
    frame = parse_lcp_frame(encoded)

    assert frame.data == payload
    assert bytes((ESC_BYTE, SYNC_BYTE)) in encoded
    assert bytes((ESC_BYTE, ESC_BYTE)) in encoded


def test_parser_handles_partial_sync_header_and_partial_escape_sequence():
    encoded = build_lcp_message(250, 254, 0x81, b"abc\x1b~xyz")
    parser = LCPStreamParser()

    assert parser.feed(b"noise~") == []
    assert parser.feed(encoded[1:8]) == []
    # Chia đúng giữa ESC và byte được escape để mô phỏng TCP partial read.
    split_index = encoded.find(bytes((ESC_BYTE, SYNC_BYTE))) + 1
    assert split_index > 0
    partial_parser = LCPStreamParser()
    assert partial_parser.feed(encoded[:split_index]) == []
    result = partial_parser.feed(encoded[split_index:])

    assert len(result) == 1
    assert result[0].data == b"abc\x1b~xyz"
    assert parser.buffered_bytes >= 0


def test_parser_returns_multiple_frames_from_one_tcp_chunk():
    first = build_lcp_message(250, 254, 0x81, b"first")
    second = build_lcp_message(250, 254, 0x82, b"second")
    parser = LCPStreamParser()

    frames = parser.feed(first + second)

    assert [frame.data for frame in frames] == [b"first", b"second"]
    assert parser.buffered_bytes == 0


def test_parser_discards_garbage_before_sync_header():
    encoded = build_lcp_message(250, 254, 0x81, b"ok")
    parser = LCPStreamParser()

    frames = parser.feed(b"garbage" + encoded)

    assert len(frames) == 1
    assert frames[0].data == b"ok"


def test_crc_mismatch_is_rejected():
    encoded = bytearray(build_lcp_message(250, 254, 0x81, b"hello"))
    encoded[-1] ^= 0x01

    with pytest.raises(FrameChecksumError):
        parse_lcp_frame(bytes(encoded))


def test_unescape_rejects_dangling_escape():
    with pytest.raises(ProtocolError):
        unescape_bytes(b"abc\x1b")


def test_unescape_rejects_escape_before_non_special_byte():
    with pytest.raises(ProtocolError):
        unescape_bytes(b"\x1bA")


def test_payload_over_255_bytes_is_rejected():
    with pytest.raises(ValueError):
        build_lcp_message(250, 254, 0x01, b"x" * 256)


def test_maximum_payload_can_be_encoded_within_documented_frame_limit():
    # Với 255 byte ESC, payload được nhân đôi trên đường truyền nhưng vẫn
    # phải nằm trong giới hạn 523 byte của tài liệu.
    encoded = build_lcp_message(0x7E, 0x1B, 0x7E, bytes((ESC_BYTE,)) * 255)
    assert len(encoded) <= 523
    assert parse_lcp_frame(encoded).data == bytes((ESC_BYTE,)) * 255


def test_parse_rejects_raw_frame_longer_than_documented_limit():
    with pytest.raises(FrameTooLargeError):
        parse_lcp_frame(b"~~" + b"x" * 522)


def test_status_byte_exposes_all_response_flags():
    status = LCPStatus(0xFC)
    assert status.is_response
    assert status.busy
    assert status.request_aborted
    assert status.no_request_active
    assert status.buffer_overrun
    assert status.not_supported
