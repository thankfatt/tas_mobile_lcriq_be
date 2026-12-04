"""Tiện ích console để kiểm tra và chẩn đoán giao tiếp LCP với LCR.iQ.

Console chỉ gửi LCP payload do người vận hành nhập; không tự diễn giải hoặc
thực hiện chuỗi nghiệp vụ Start/Stop/End. Mọi command đều đi qua LCPClient để
được kiểm tra frame, CRC, địa chỉ, response status và Message Identifier.
"""

from __future__ import annotations

import argparse
import os
import socket
from typing import Sequence

from dotenv import load_dotenv

from lcp.client import LCPClient, LCPResponse
from lcp.exceptions import (
    CommandOutcomeUnknownError,
    DeviceBusyError,
    LCPError,
)

# Các Return Code dưới đây lấy từ bảng Return Codes trong LCP Revision L.
# Những mã không có trong bảng sẽ được hiển thị ở dạng hex, không tự suy diễn.
LCP_RETURN_CODES = {
    0: "Yêu cầu hoàn thành thành công",
    33: "Field number không hợp lệ",
    34: "Dữ liệu không tương thích với kiểu field",
    35: "Không thể ghi field ở mode hiện tại",
    36: "Command number không hợp lệ",
    37: "Device address không hợp lệ",
    38: "Request đã được đưa vào hàng đợi",
    39: "Không có queued request",
    40: "Queued request đã được abort thành công",
    41: "Request đã abort nhưng thiết bị vẫn đang xử lý",
    42: "Request đã đến giai đoạn không thể abort",
    120: "Trạng thái LCR hiện tại không cho phép thao tác",
    121: "Command bị bỏ qua do delivery ticket đang pending",
    125: "Đã đến cuối danh sách transaction",
    126: "Đã đến cuối transaction list và có thể đã mất record do queue đầy",
}


def parse_hex_input(value: str) -> bytes:
    """Chuyển dữ liệu HEX do người vận hành nhập thành bytes.

    Chấp nhận: `28`, `40 00 04`, `40,00,04`, `400004`, `0x40 0x00 0x04`.

    Raises:
        ValueError: Nếu HEX sai định dạng, có byte ngoài 0..255 hoặc quá 255 byte.
    """
    normalized = value.strip().replace(",", " ")
    if not normalized:
        raise ValueError("Bạn chưa nhập dữ liệu HEX")

    parts = normalized.split()
    try:
        if len(parts) == 1:
            token = parts[0]
            if token.lower().startswith("0x"):
                token = token[2:]
            if len(token) % 2:
                raise ValueError("Chuỗi HEX liền phải có số ký tự chẵn")
            data = bytes.fromhex(token)
        else:
            values: list[int] = []
            for part in parts:
                token = part[2:] if part.lower().startswith("0x") else part
                if not token or len(token) > 2:
                    raise ValueError(f"Byte HEX không hợp lệ: {part!r}")
                values.append(int(token, 16))
            data = bytes(values)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Không thể phân tích HEX: {exc}") from exc

    if not data:
        raise ValueError("Payload LCP không được rỗng")
    if len(data) > 255:
        raise ValueError("LCP payload tối đa 255 byte theo tài liệu Revision L")
    return data


def format_response(response: LCPResponse) -> str:
    """Tạo nội dung chẩn đoán từ response đã được LCPClient xác thực."""
    frame = response.frame
    status = frame.status
    payload = response.payload
    lines = [
        "[RECV] LCP response hợp lệ",
        f"  To node       : {frame.to_node}",
        f"  From node     : {frame.from_node}",
        f"  Status        : 0x{status.raw:02X}",
        f"  Message ID    : {status.message_id}",
        f"  Payload length: {len(payload)}",
        f"  CRC           : 0x{frame.crc:04X}",
        f"  Payload HEX   : {payload.hex(' ') if payload else '<empty>'}",
    ]
    if response.return_code is not None:
        rc = response.return_code
        description = LCP_RETURN_CODES.get(rc, "Không có mô tả trong bảng Return Code đã tích hợp")
        lines.append(f"  Return Code   : {rc} (0x{rc:02X}) – {description}")
    if len(payload) > 1:
        lines.append(f"  Device/status : 0x{payload[1]:02X}")
    lines.append(f"  Raw frame     : {frame.raw.hex(' ')}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Tạo parser cho console utility."""
    parser = argparse.ArgumentParser(
        prog="lcp_console",
        description="Console gửi/nhận LCP HEX với thiết bị LCR.iQ.",
    )
    parser.add_argument("--host", default=os.getenv("LCR_HOST", "127.0.0.1"), help="IP/hostname thiết bị.")
    parser.add_argument("--port", type=int, default=int(os.getenv("LCR_PORT", "10000")), help="TCP port.")
    parser.add_argument("--to-node", type=int, default=int(os.getenv("LCR_TO_NODE", "250")), help="Destination node của LCR.")
    parser.add_argument("--from-node", type=int, default=int(os.getenv("LCR_FROM_NODE", "254")), help="Node address của host.")
    parser.add_argument("--connect-timeout", type=float, default=float(os.getenv("LCR_CONNECT_TIMEOUT", "3.0")))
    parser.add_argument("--read-timeout", type=float, default=float(os.getenv("LCR_READ_TIMEOUT", "2.0")))
    return parser


def _print_exception(exc: Exception) -> None:
    print(f"[ERROR] {type(exc).__name__}: {exc}")
    response = getattr(exc, "response", None)
    if isinstance(response, LCPResponse):
        print(format_response(response))
    if isinstance(exc, DeviceBusyError):
        print("[HINT] Dùng 'check' để hỏi trạng thái request delayed hoặc 'abort' để yêu cầu hủy.")
    elif isinstance(exc, CommandOutcomeUnknownError):
        print("[SAFETY] Không gửi lại command này. Hãy reconnect và đọc trạng thái thiết bị trước.")


def interactive_loop(client: LCPClient) -> None:
    """Nhận HEX command và lệnh tiện ích trong terminal."""
    print("\n=== LCR.iQ LCP Console ===")
    print("Nhập HEX payload, ví dụ: 28 hoặc 40 00 04")
    print("Lệnh: check | abort | reconnect | help | q")
    print("Lưu ý: payload điều khiển thiết bị chỉ nhập khi bạn hiểu tác động của command.\n")

    while True:
        try:
            command = input("lcp> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n[*] Kết thúc console.")
            break
        if not command:
            continue
        lowered = command.lower()
        if lowered in {"q", "quit", "exit"}:
            break
        if lowered == "help":
            print("Nhập HEX LCP; check=Message 0x7D; abort=Message 0x7E; reconnect=tạo TCP/LCP session mới; q=thoát.")
            continue

        try:
            if lowered == "reconnect":
                client.disconnect()
                client.connect()
                response = client.synchronize()
                print(format_response(response))
                continue
            if lowered == "check":
                response = client.check_delayed_request()
            elif lowered == "abort":
                response = client.abort_delayed_request()
            else:
                payload = parse_hex_input(command)
                print(f"[SEND] Payload: {payload.hex(' ')}")
                response = client.send_command(payload)
            print(format_response(response))
        except (LCPError, OSError, ValueError, socket.timeout) as exc:
            _print_exception(exc)
        except Exception as exc:  # Giữ console sống để người vận hành xem lỗi.
            _print_exception(exc)


def main(argv: Sequence[str] | None = None) -> int:
    """Kết nối thiết bị, đồng bộ LCP và mở vòng lặp console.

    Returns:
        int: Mã thoát 0 khi đóng bình thường, 1 nếu không thể kết nối.
    """
    load_dotenv()
    args = build_parser().parse_args(argv)
    client = LCPClient(
        host=args.host,
        port=args.port,
        to_node=args.to_node,
        from_node=args.from_node,
        connect_timeout=args.connect_timeout,
        read_timeout=args.read_timeout,
    )
    try:
        client.connect()
        print(f"[*] Đã kết nối TCP tới {args.host}:{args.port}")
        response = client.synchronize()
        print(format_response(response))
        interactive_loop(client)
        return 0
    except (LCPError, OSError, socket.timeout) as exc:
        _print_exception(exc)
        return 1
    finally:
        client.disconnect()
        print("[*] Đã đóng LCP connection.")


if __name__ == "__main__":
    raise SystemExit(main())
