import socket
import struct 

# IP_ADDRESS can setup on LCR.iQ (I/O Setup)
IP_ADDRESS = "192.168.1.100" 
# WF0 & BT0 & ET0: 10000 / WF1 & ET1: 10001
PORT = 10000

TO_NODE = 250
FROM_NODE = 254
ESC = 0x1B
SYNC_BYTE = 0x7E

LCP_RC_CODES = {
    0x00: "Thành công (OK)",
    0x01: "Message ID không hợp lệ",
    0x02: "Địa chỉ nút không đúng",
    0x03: "Lỗi CRC",
    0x04: "Dữ liệu không hợp lệ / sai định dạng",
    0x05: "Timeout",
    0x06: "Thiết bị bận",
    0x07: "Field không tồn tại",
    0x08: "Giá trị ngoài phạm vi cho phép",
    0x09: "Field chỉ đọc (Read-only)",
    0x0A: "Thiết bị chưa được cấu hình",
    0x0B: "Mật khẩu / quyền truy cập bị từ chối",
    0x26: "Lệnh đã được đưa vào hàng đợi (queued)",
    0xFF: "Lỗi không xác định",
}

def get_rc_description(rc):
    if rc is None:
        return "Không nhận được phản hồi"
    return LCP_RC_CODES.get(rc, f"Mã không xác định (0x{rc:02X})")

# ==========================================
# CRC16 & ĐÓNG GÓI / GIẢI MÃ KHUNG LCP
# ==========================================
def calculate_crc16(data: bytes) -> int:
    crc = 0x7E7E
    for byte in data:
        for i in range(7, -1, -1):
            xor_flag = (crc & 0x8000) != 0
            crc = ((crc << 1) & 0xFFFF) | ((byte >> i) & 0x01)
            if xor_flag:
                crc ^= 0x1021
    return crc

def append_escaped_byte(byte_val: int, buf: bytearray):
    if byte_val in (ESC, SYNC_BYTE):
        buf.append(ESC)
    buf.append(byte_val)


def build_lcp_message(to_node: int, from_node: int, status: int, data: bytes) -> bytes:
    """Đóng gói tin LCP hoàn chỉnh (giống bản gốc): SYNC + header + data + CRC, có escape."""
    header_var = bytes([to_node, from_node, status, len(data)]) + data
    crc = calculate_crc16(header_var)
    crc_low = crc & 0xFF
    crc_high = (crc >> 8) & 0xFF

    msg = bytearray([SYNC_BYTE, SYNC_BYTE])
    for b in header_var:
        append_escaped_byte(b, msg)
    append_escaped_byte(crc_low, msg)
    append_escaped_byte(crc_high, msg)
    return bytes(msg)


def unescape_lcp_message(raw_data: bytes) -> bytes:
    unescaped = bytearray()
    i = 0
    n = len(raw_data)
    while i < n:
        if raw_data[i] == ESC and i + 1 < n:
            unescaped.append(raw_data[i + 1])
            i += 2
        else:
            unescaped.append(raw_data[i])
            i += 1
    return bytes(unescaped)


# ==========================================
# DỊCH PAYLOAD RA DẠNG DỄ ĐỌC
# ==========================================
def decode_payload_readable(payload: bytes) -> str:
    """Tạo bản dịch dễ đọc từ payload đã bóc tách (rc + dev_status + data)."""
    if not payload:
        return "<không có dữ liệu>"

    rc = payload[0]
    rc_desc = get_rc_description(rc)
    lines = [f"Return Code : 0x{rc:02X} - {rc_desc}"]

    if len(payload) >= 2:
        dev_status = payload[1]
        lines.append(f"Device Status : 0x{dev_status:02X}")

    if len(payload) > 2:
        data_bytes = payload[2:]
        # Thử đoán dạng dữ liệu: số nguyên 32-bit, số thực, hoặc ASCII
        guesses = []
        if len(data_bytes) == 4:
            try:
                as_int = struct.unpack(">i", data_bytes)[0]
                guesses.append(f"int32(BE)={as_int}")
            except struct.error:
                pass
            try:
                as_float = struct.unpack(">f", data_bytes)[0]
                guesses.append(f"float(BE)={as_float:.4f}")
            except struct.error:
                pass
        ascii_str = data_bytes.decode("ascii", errors="replace").strip("\x00").strip()
        if ascii_str:
            guesses.append(f"ascii='{ascii_str}'")
        guesses.append(f"raw_bytes={list(data_bytes)}")
        lines.append("Data : " + " | ".join(guesses))

    return "\n".join(lines)


# ==========================================
# CLIENT KẾT NỐI TỚI LCR.iQ
# ==========================================
class LCPConsoleClient:
    def __init__(self, ip: str, port: int, to_node: int, from_node: int):
        self.ip = ip
        self.port = port
        self.to_node = to_node
        self.from_node = from_node
        self.seq_bit = 0
        self.sock = None

    def connect(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(2.0)
        self.sock.connect((self.ip, self.port))
        print(f"[*] Đã kết nối tới LCR.iQ ({self.ip}:{self.port})")

    def disconnect(self):
        if self.sock:
            self.sock.close()
            print("[*] Đã đóng kết nối.")

    def send_and_print(self, msg_data: bytes, sync: bool = False):
        """Gửi 1 lệnh LCP, nhận phản hồi, in ra HEX thô + bản dịch dễ đọc."""
        status = 0x00
        if sync:
            status |= 0x02
        else:
            self.seq_bit ^= 1
            status |= self.seq_bit

        packet = build_lcp_message(self.to_node, self.from_node, status, msg_data)
        print(f"\n[SEND] {packet.hex(' ')}")
        self.sock.sendall(packet)

        raw_resp = self.sock.recv(1024)
        if not raw_resp or len(raw_resp) < 6:
            print("[RECV] <không nhận được phản hồi hợp lệ>")
            return None

        # ---- Bản HEX thô ----
        print(f"[RECV] {raw_resp.hex(' ')}")

        # ---- Giải mã & bản dịch dễ đọc ----
        clean_data = unescape_lcp_message(raw_resp[2:])  # bỏ 2 byte SYNC đầu
        res_len = clean_data[3]
        payload = clean_data[4:4 + res_len]

        # print(f"[RECV - HEX đã giải escape] {clean_data.hex(' ')}")
        print("[RECV - Bản dịch]")
        print(decode_payload_readable(payload))

        return payload


# ==========================================
# VÒNG LẶP NHẬP HEX LIÊN TỤC
# ==========================================
def parse_hex_input(text: str) -> bytes:
    """Chuyển chuỗi hex người dùng nhập thành bytes.
    Chấp nhận các dạng: '28', '40 00 04', '40,00,04', '400004', '0x40 0x00 0x04'."""
    text = text.strip()
    # Bỏ tiền tố 0x, dấu phẩy -> khoảng trắng
    text = text.replace(",", " ").replace("0x", "").replace("0X", "")
    parts = text.split()
    if len(parts) > 1:
        return bytes(int(p, 16) for p in parts)
    # Không có khoảng trắng -> coi là chuỗi hex liền (vd '400004')
    hex_str = parts[0] if parts else ""
    if len(hex_str) % 2 != 0:
        raise ValueError("Chuỗi hex phải có số ký tự chẵn")
    return bytes.fromhex(hex_str)


def interactive_loop(client: LCPConsoleClient):
    """Cho phép nhập tay dữ liệu lệnh LCP (hex) rồi gửi/nhận liên tục.
    Lưu ý: chỉ cần nhập PHẦN DATA của lệnh (vd '28' cho Get Delivery Status,
    '40 00 04' cho Get Extended Field 4) — hàm sẽ tự đóng gói SYNC/CRC/escape.
    Gõ 'sync' để gửi bắt tay phiên (sync bit), 'q' hoặc 'exit' để thoát."""
    print("\n=== CHẾ ĐỘ NHẬP HEX LIÊN TỤC ===")
    # print("Nhập data lệnh dạng hex, ví dụ: 28   |   40 00 04   |   400004")
    print("Gõ 'sync' để gửi gói bắt tay (sync bit). Gõ 'q' để thoát.\n")

    while True:
        try:
            user_input = input(">> Nhập hex data: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n[*] Kết thúc chế độ nhập.")
            break

        if not user_input:
            continue
        if user_input.lower() in ("q", "quit", "exit"):
            print("[*] Kết thúc chế độ nhập.")
            break

        sync_mode = user_input.lower() == "sync"
        try:
            msg_data = bytes([0x00]) if sync_mode else parse_hex_input(user_input)
        except ValueError as exc:
            print(f"[LỖI] Không đọc được hex: {exc}")
            continue

        try:
            client.send_and_print(msg_data, sync=sync_mode)
        except socket.timeout:
            print("[LỖI] Timeout - không nhận được phản hồi từ thiết bị.")
        except Exception as exc:
            print(f"[LỖI] {type(exc).__name__}: {exc}")

if __name__ == "__main__":
    client = LCPConsoleClient(IP_ADDRESS, PORT, TO_NODE, FROM_NODE)
    client.connect()
    try:
        # Bắt tay phiên đầu tiên (sync bit)
        client.send_and_print(bytes([0x00]), sync=True)

        # Vào chế độ nhập hex liên tục để tự gửi/nhận
        interactive_loop(client)
    finally:
        client.disconnect()