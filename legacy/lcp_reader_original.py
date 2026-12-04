import socket
import struct
import time
import traceback
import json
import threading
import http.server
import socketserver
import urllib.parse

# ==========================================
# CẤU HÌNH KẾT NỐI & NÓD
# ==========================================
IP_ADDRESS = "192.168.1.30"
PORT = 10000  
TO_NODE = 250       
FROM_NODE = 254         

ESC = 0x1B
SYNC_BYTE = 0x7E

# ==========================================
# BẢNG MÃ LCP RETURN CODE
# ==========================================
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
    0x10: "Không có quyền thực hiện lệnh này",
    0x18: "Không có mẻ đang hoạt động",
    0x20: "Lỗi nội bộ thiết bị",
    0x22: "Thiết bị không sẵn sàng / đang khởi động",
    0x24: "Lệnh bị hủy (aborted)",
    0x25: "Lệnh đang chờ xử lý (pending)",
    0x26: "Lệnh đã được đưa vào hàng đợi (queued) — thiết bị sẽ thực thi khi sẵn sàng (KHÔNG PHẢI lỗi!)",
    0x27: "Thiết bị đang ở chế độ bảo trì",
    0x28: "Preset chưa được thiết lập",
    0x2A: "Thiết bị đang bận, hãy thử lại",
    0x30: "Dữ liệu đọc không hợp lệ",
    0xFF: "Lỗi không xác định",
}

def get_rc_description(rc) -> str:
    """Tra cứu mô tả mã LCP Return Code"""
    if rc is None:
        return "Không nhận được phản hồi từ thiết bị"
    return LCP_RC_CODES.get(rc, f"Mã không xác định (0x{rc:02X} = {rc}d)")

# ==========================================
# BIT TRẠNG THÁI DELIVERY (theo tài liệu LCR.iQ)
# ==========================================

# Delivery Code bits (del_code từ Get Delivery Status 0x28)
DEL_CODE_FLOW_ACTIVE       = 0x0004  # Đang có dòng chảy thực tế qua đồng hồ
DEL_CODE_DELIVERY_ACTIVE   = 0x0008  # Mẻ hàng đang hoạt động (★ quan trọng nhất)
DEL_CODE_BEGIN_DELIVERY    = 0x0400  # Mẻ đang trong quá trình khởi động
DEL_CODE_QUEUED            = 0x0800  # Mẻ đang chờ trong hàng đợi (LCR.iQ)
DEL_CODE_TICKET_PENDING    = 0x0001  # Vé cũ chưa in → không thể start mẻ mới
DEL_CODE_TX_SAVED          = 0x8000  # Giao dịch đã được lưu vào bộ nhớ NV → sẵn sàng đọc

# Delivery Status bits (del_status từ Get Delivery Status 0x28)
DEL_STATUS_PRESET_REACHED  = 0x0080  # Đã đạt mức Preset → mẻ kết thúc
DEL_STATUS_NO_FLOW         = 0x0100  # Không có dòng chảy → mẻ bị dừng tự động
DEL_STATUS_STOP_REQUEST    = 0x0200  # Đã nhận lệnh Tạm dừng (cmd 0x01) → xác nhận Pause thành công
DEL_STATUS_END_REQUEST     = 0x0400  # Đã nhận lệnh Kết thúc mẻ (cmd 0x02) → xác nhận End thành công
DEL_STATUS_PRESET_ERROR    = 0x1000  # Lỗi Preset → không thể start
DEL_STATUS_PRINTER_ERROR   = 0x4000  # Lỗi máy in → không thể start

# ==========================================
# THUẬT TOÁN CRC & XỬ LÝ KHUNG TIN LCP
# ==========================================
def calculate_crc16(data: bytes) -> int:
    """Tính CRC16 LCP (Polynomial 0x1021) dựa trên tài liệu trang 4/8"""
    crc = 0x7E7E  # Seed CRC mặc định khi dựng header ~~
    for byte in data:
        for i in range(7, -1, -1):
            xor_flag = (crc & 0x8000) != 0
            crc = ((crc << 1) & 0xFFFF) | ((byte >> i) & 0x01)
            if xor_flag:
                crc ^= 0x1021
    return crc

def append_escaped_byte(byte_val: int, raw_buf: bytearray):
    """Xử lý Escape sequence cho byte đặc biệt (~ và ESC)"""
    if byte_val in (ESC, SYNC_BYTE):
        raw_buf.append(ESC)
    raw_buf.append(byte_val)

def build_lcp_message(to_node: int, from_node: int, status: int, data: bytes) -> bytes:
    """Đóng gói tin LCP hoàn chỉnh để gửi tới LCR"""
    # 1. Tạo phần payload dữ liệu để tính CRC
    header_var = bytes([to_node, from_node, status, len(data)]) + data
    
    # 2. Tính CRC
    crc = calculate_crc16(header_var)
    crc_low = crc & 0xFF
    crc_high = (crc >> 8) & 0xFF
    
    # 3. Đóng gói hoàn chỉnh kèm Escape Character
    msg = bytearray([SYNC_BYTE, SYNC_BYTE])
    
    for b in header_var:
        append_escaped_byte(b, msg)
        
    append_escaped_byte(crc_low, msg)
    append_escaped_byte(crc_high, msg)
    
    return bytes(msg)

def unescape_lcp_message(raw_data: bytes) -> bytes:
    """Giải mã Escape Sequences từ dữ liệu nhận về"""
    unescaped = bytearray()
    i = 0
    n = len(raw_data)
    while i < n:
        if raw_data[i] == ESC and i + 1 < n:
            unescaped.append(raw_data[i+1])
            i += 2
        else:
            unescaped.append(raw_data[i])
            i += 1
    return bytes(unescaped)

# ==========================================
# LỚP GIAO TIẾP VỚI LCRiQ
# ==========================================
class LCClient:
    def __init__(self, ip: str, port: int, to_node: int = 250, from_node: int = 255):
        self.ip = ip
        self.port = port
        self.to_node = to_node
        self.from_node = from_node
        self.seq_bit = 0
        self.sock = None
        self._cmd_lock = threading.Lock()  # Bảo vệ send_command khỏi concurrent access

    def log_frame(self, label: str, data: bytes):
        if data is None:
            print(f"[{label}] <no data>")
            return
        try:
            print(f"[{label}] len={len(data)} bytes | {data.hex(sep=' ')}")
        except TypeError:
            print(f"[{label}] len={len(data)} bytes | {data.hex()}")

    def connect(self):
        """Khởi tạo kết nối Socket TCP"""
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(1.0)
            self.sock.connect((self.ip, self.port))
            print(f"[*] Đã kết nối thành công tới LCR.iQ ({self.ip}:{self.port})")
        except Exception as exc:
            print(f"[ERROR] Connect failed: {type(exc).__name__}: {exc}")
            traceback.print_exc()
            raise

    def disconnect(self):
        if self.sock:
            self.sock.close()
            print("[*] Đã đóng kết nối.")

    def send_command(self, msg_data: bytes, sync: bool = False) -> bytes:
        """Gửi lệnh LCP và nhận phản hồi từ LCR.iQ (thread-safe)"""
        with self._cmd_lock:
            status = 0x00
            if sync:
                status |= 0x02  # Thiết lập Sync Bit cho phiên làm việc đầu tiên
            else:
                self.seq_bit ^= 1  # Toggle Sequence Identifier Bit (0x01)
                status |= self.seq_bit

            packet = build_lcp_message(self.to_node, self.from_node, status, msg_data)
            self.log_frame('SEND', packet)
            try:
                self.sock.sendall(packet)
            except Exception as exc:
                print(f"[ERROR] sendall failed: {type(exc).__name__}: {exc}")
                traceback.print_exc()
                raise

            try:
                raw_resp = self.sock.recv(1024)
            except Exception as exc:
                print(f"[ERROR] recv failed: {type(exc).__name__}: {exc}")
                traceback.print_exc()
                raise

            if not raw_resp:
                print("[ERROR] Received empty response from device")
                return None
            if len(raw_resp) < 6:
                print(f"[ERROR] Received too-short response ({len(raw_resp)} bytes)")
                self.log_frame('RECV_RAW', raw_resp)
                return None

            self.log_frame('RECV_RAW', raw_resp)
            clean_data = unescape_lcp_message(raw_resp[2:])
            self.log_frame('RECV_UNESCAPED', clean_data)

            try:
                res_len = clean_data[3]
            except IndexError as exc:
                print(f"[ERROR] Response header too short: {type(exc).__name__}: {exc}")
                traceback.print_exc()
                return None

            payload = clean_data[4:4 + res_len]
            print(f"[INFO] Parsed payload length={len(payload)}")
            self.log_frame('PAYLOAD', payload)
            return payload

    def get_extended_field(self, field_num: int):
        """Đọc Extended Field Data (Msg ID 0x40 - Khuyên dùng cho LCR.iQ)"""
        # MsgID: 0x40, fieldNum: 2-bytes Unsigned Short (Big-Endian MSB first)
        req_data = struct.pack(">BH", 0x40, field_num)
        payload = self.send_command(req_data)
        
        if payload and len(payload) >= 2:
            rc = payload[0]          # Return Code (00 = OK)
            dev_status = payload[1]  # Device Status Byte
            field_bytes = payload[2:]
            return rc, dev_status, field_bytes
        return None, None, None

    def get_delivery_status(self):
        """Đọc trạng thái vận hành & Alarms/Codes (Msg ID 0x28)"""
        req_data = bytes([0x28])
        payload = self.send_command(req_data)
        print(f"[TX] get_delivery_status payload={payload.hex(' ') if payload else 'None'}")
        if payload and len(payload) >= 6:
            rc = payload[0]
            dev_status = payload[1]
            del_status = struct.unpack(">H", payload[2:4])[0] # Big-endian
            del_code = struct.unpack(">H", payload[4:6])[0]   # Big-endian
            return rc, dev_status, del_status, del_code
        return None

    def get_oldest_transaction(self) -> dict | None:
        """
        Lấy bản ghi giao dịch CỤ NHẤT được lưu trong thiết bị (Msg 0x2A).
        Theo tài liệu: 0x2A không có tham số index, luôn lấy bản ghi cũ nhất.
        Sau khi đọc xong nên gọi delete_oldest_transaction() để giải phóng bộ nhớ.
        Cấu trúc payload (Big-Endian):
          [0]     rc           (1 byte)
          [1:5]   temperature  (float 32-bit)
          [5:9]   customer_id  (unsigned long 32-bit)
          [9:13]  sale_number  (signed long 32-bit)
          [13:17] gross        (signed long 32-bit, đơn vị x100)
          [17:21] net          (signed long 32-bit, đơn vị x100)
          [0x1D:0x29] date_time (12 bytes ASCII)
        """
        payload = self.send_command(bytes([0x2A]))
        print(f"[TX] get_oldest_transaction payload={payload.hex(' ') if payload else 'None'}")

        if not payload:
            return None

        rc = payload[0]
        if rc != 0:
            print(f"[TX] Không có giao dịch nào được lưu (rc={rc})")
            return None

        try:
            temp        = struct.unpack('>f', payload[1:5])[0]   if len(payload) >= 5  else None
            customer_id = struct.unpack('>I', payload[5:9])[0]   if len(payload) >= 9  else None
            sale_num    = struct.unpack('>i', payload[9:13])[0]  if len(payload) >= 13 else None
            gross_raw   = struct.unpack('>i', payload[13:17])[0] if len(payload) >= 17 else None
            net_raw     = struct.unpack('>i', payload[17:21])[0] if len(payload) >= 21 else None
            date_time   = ""
            if len(payload) >= 0x1D + 12:
                date_time = payload[0x1D:0x1D+12].decode('ascii', errors='ignore').strip('\x00').strip()

            return {
                "rc": rc,
                "temperature":   round(temp, 3)         if temp        is not None else None,
                "customer_id":   customer_id,
                "sale_number":   sale_num,
                "gross_volume":  round(gross_raw / 100.0, 2) if gross_raw is not None else None,
                "net_volume":    round(net_raw   / 100.0, 2) if net_raw   is not None else None,
                "date_time":     date_time,
                "raw_hex":       payload.hex(' '),
            }
        except Exception as exc:
            print(f"[TX] Lỗi phân tích transaction: {exc}")
            traceback.print_exc()
            return None

    def delete_oldest_transaction(self) -> bool:
        """
        Xóa bản ghi giao dịch cũ nhất (Msg 0x2B).
        Gọi sau khi đã đọc thành công bằng get_oldest_transaction().
        """
        payload = self.send_command(bytes([0x2B]))
        print(f"[TX] delete_oldest_transaction payload={payload.hex(' ') if payload else 'None'}")
        if payload and payload[0] == 0:
            print("[TX] ✓ Xóa transaction thành công")
            return True
        print(f"[TX] ✗ Xóa thất bại (rc={payload[0] if payload else None})")
        return False

    def get_all_transactions(self, max_count: int = 50, auto_delete: bool = False) -> list:
        """
        Lấy tất cả bản ghi giao dịch đang có trong thiết bị.
        Vòng lặp: đọc 0x2A cho đến khi rc != 0 (hết bản ghi).

        Lưu ý: Nếu auto_delete=False, thiết bị luôn trả về cùng một bản ghi cũ nhất.
        Chỉ đọc tối đa 1 lần khi không xóa, hoặc dùng auto_delete=True để đọc hết danh sách.
        """
        transactions = []

        if not auto_delete:
            # Không xóa = chỉ đọc được 1 bản ghi (bản ghi cũ nhất)
            tx = self.get_oldest_transaction()
            if tx:
                transactions.append(tx)
        else:
            # Xóa sau mỗi lần đọc → lấy được toàn bộ danh sách
            for i in range(max_count):
                tx = self.get_oldest_transaction()
                if tx is None:
                    break
                transactions.append(tx)
                self.delete_oldest_transaction()

        print(f"[TX] Đọc được {len(transactions)} giao dịch")
        return transactions

    def get_ticket_lines(self) -> list:
        """
        Lấy toàn bộ nội dung vé (Ticket Lines) của mẻ gần nhất.
        Quy trình:
          - 0x2C: Lấy dòng đầu tiên của vé
          - 0x2D: Lấy các dòng tiếp theo (lặp đến khi nhận dòng rỗng hoặc rc != 0)
        """
        lines = []

        # Dòng đầu tiên
        payload = self.send_command(bytes([0x2C]))
        if not payload or payload[0] != 0:
            print(f"[TICKET] Không có vé (rc={payload[0] if payload else None})")
            return lines

        def extract_line(pl):
            """Trích xuất chuỗi ASCII từ payload (bỏ rc + dev_status đầu)"""
            raw = pl[2:] if len(pl) > 2 else pl[1:]
            return raw.decode('ascii', errors='replace').strip('\x00').rstrip()

        first_line = extract_line(payload)
        if first_line:
            lines.append(first_line)
        print(f"[TICKET] Dòng 1: {first_line!r}")

        # Các dòng tiếp theo
        for line_num in range(2, 200):  # giới hạn 200 dòng
            payload = self.send_command(bytes([0x2D]))
            if not payload or payload[0] != 0:
                print(f"[TICKET] Kết thúc vé ở dòng {line_num} (rc={payload[0] if payload else None})")
                break
            line = extract_line(payload)
            print(f"[TICKET] Dòng {line_num}: {line!r}")
            if not line:  # Dòng rỗng = kết thúc
                break
            lines.append(line)

        return lines

    def get_last_delivery_fields(self) -> dict:
        """
        Lấy thông tin mẻ hàng gần nhất qua các Field đặc biệt của LCR.iQ:
          Field 22  (SaleNumber_WM)  : Số mẻ hàng hiện tại        (0x20, field < 256)
          Field 0   (ProductNumber)  : Mã sản phẩm mẻ gần nhất    (0x20, field < 256)
          Field 89  (DeliveryStart)  : Thời điểm bắt đầu mẻ       (0x40, extended, ASCII)
          Field 90  (DeliveryFinish) : Thời điểm kết thúc mẻ      (0x40, extended, ASCII)
          Field 262 (LastGrossQty)   : Thể tích thực in trên vé   (0x40, extended)
          Field 263 (LastNetQty)     : Thể tích tịnh (đã bù nhiệt)(0x40, extended)

        Lưu ý: field 89/90 trên nhiều thiết bị LCR.iQ là chuỗi ASCII (timestamp),
        nên đọc raw bytes rồi decode thay vì ép kiểu số.
        """
        result = {}

        # Field số nhỏ (< 256): dùng Get Field Data (0x20)
        def read_field_std(fid, fmt):
            size = struct.calcsize(fmt)
            payload = self.send_command(bytes([0x20, fid & 0xFF]))
            if payload and payload[0] == 0 and len(payload) >= 2 + size:
                return struct.unpack(fmt, payload[2:2 + size])[0]
            return None

        # Field số lớn (> 255): dùng Get Extended Field Data (0x40)
        def read_ext(fid, fmt):
            rc, _, raw = self.get_extended_field(fid)
            if rc == 0 and raw and len(raw) >= struct.calcsize(fmt):
                return struct.unpack(fmt, raw[:struct.calcsize(fmt)])[0]
            return None

        # Field số lớn dạng chuỗi ASCII (timestamp) qua Extended Field
        def read_ext_ascii(fid, max_len=20):
            rc, _, raw = self.get_extended_field(fid)
            if rc == 0 and raw:
                return raw[:max_len].decode('ascii', errors='ignore').strip('\x00').strip()
            return None

        result["sale_number"] = read_field_std(22, '>i')   # Signed 32-bit, field 22 < 256
        result["product_id"]  = read_field_std(0, '>i')    # Field 0 - ProductNumber, field < 256

        result["start_time"]  = read_ext_ascii(89)          # Field 89 - DeliveryStart (ASCII)
        result["finish_time"] = read_ext_ascii(90)           # Field 90 - DeliveryFinish (ASCII)

        result["last_gross_qty"] = read_ext(262, '>i')       # Field 262 - LCR.iQ specific
        result["last_net_qty"]   = read_ext(263, '>i')       # Field 263 - LCR.iQ specific

        # Chia 100 nếu giá trị hợp lệ (đơn vị thiết bị x100)
        if result["last_gross_qty"] is not None:
            result["last_gross_qty"] = round(result["last_gross_qty"] / 100.0, 2)
        if result["last_net_qty"] is not None:
            result["last_net_qty"] = round(result["last_net_qty"] / 100.0, 2)

        print(f"[TX] Last delivery fields: {result}")
        return result

    # --- Giữ lại các method cũ để tương thích (deprecated) ---
    def get_transaction_record(self, record_index: int = 0):
        """[DEPRECATED] Dùng get_oldest_transaction() thay thế.
        Theo tài liệu, 0x2A không có index — luôn trả về bản ghi cũ nhất."""
        return self.get_oldest_transaction()

    def get_transaction_records(self, count: int = 5):
        """[DEPRECATED] Dùng get_all_transactions() thay thế."""
        return self.get_all_transactions(max_count=count, auto_delete=False)

    def set_field(self, field_num: int, value_bytes: bytes) -> tuple:
        """
        Ghi dữ liệu vào Field (Msg ID 0x21 - Set Field Data).
        Dùng cho Preset (field 5 = Gross Preset, field 6 = Net Preset).
        Format: [0x21, field_num (1 byte), data_bytes...]
        """
        req_data = bytes([0x21, field_num & 0xFF]) + value_bytes
        print(f"[SET_FIELD] Gửi: {req_data.hex(' ')}")
        payload = self.send_command(req_data)
        if payload and len(payload) >= 2:
            rc = payload[0]          # Return Code (00 = OK)
            dev_status = payload[1]  # Device Status Byte
            return rc, dev_status
        return None, None

    def set_extended_field(self, field_num: int, value_bytes: bytes) -> tuple:
        """
        Ghi dữ liệu vào Extended Field (Msg ID 0x41 - Set Extended Field Data).
        Field number dùng 2 bytes (Big-Endian), dành cho field số lớn (> 255).
        Format: [0x41, fieldNum_MSB, fieldNum_LSB, data_bytes...]
        """
        req_data = struct.pack('>BH', 0x41, field_num) + value_bytes
        payload = self.send_command(req_data)
        if payload and len(payload) >= 2:
            rc = payload[0]
            dev_status = payload[1]
            return rc, dev_status
        return None, None

    def start_delivery(self, preset_volume: int = 0, preset_field: int = 5) -> dict:
        """
        Bắt đầu mẻ (Delivery) trên thiết bị LCR.iQ.

        Quy trình:
          1. Set Field Data (Msg 0x21) - ghi giá trị Preset vào field 1-byte
             (field 5 = Gross Preset, field 6 = Net Preset)
          2. Issue Command (Msg 0x24, Command 0x00) - ra lệnh bắt đầu giao hàng

        Args:
            preset_volume : Giá trị đặt trước (đơn vị thiết bị)
            preset_field  : Số field Preset (5 = Gross, 6 = Net)
        """
        result = {"success": False, "steps": []}

        # --- Bước 1: Set Preset dùng Msg 0x21 (Set Field Data) ---
        # Dùng Unsigned 32-bit Big-Endian theo tài liệu LCP
        print(f"[START] Bước 1: Set Field Data (0x21) field={preset_field}, value={preset_volume}")
        val_bytes = struct.pack('>I', int(preset_volume))  # Unsigned 32-bit Big-Endian
        rc, dev_status = self.set_field(preset_field, val_bytes)
        step1 = {
            "step": "set_field_preset",
            "msg_id": "0x21",
            "field": preset_field,
            "value": preset_volume,
            "rc": rc,
            "dev_status": dev_status,
        }
        result["steps"].append(step1)
        if rc is None or rc != 0:
            result["error"] = f"Set Preset thất bại (rc={rc})"
            print(f"[START] ✗ Set Preset thất bại: rc={rc}")
            return result
        print(f"[START] ✓ Set Preset OK: rc={rc}, dev_status={dev_status}")

        # --- Bước 2: Issue Command START (0x24, 0x00) ---
        print("[START] Bước 2: Issue Command START (0x24 / cmd=0x00)")
        payload = self.send_command(bytes([0x24, 0x00]))
        rc2 = payload[0] if payload else None
        dev_status2 = payload[1] if (payload and len(payload) >= 2) else None
        rc2_desc = get_rc_description(rc2)
        step2 = {
            "step": "issue_command_start",
            "msg_id": "0x24",
            "command": "0x00",
            "rc": rc2,
            "rc_hex": f"0x{rc2:02X}" if rc2 is not None else None,
            "rc_description": rc2_desc,
            "dev_status": dev_status2,
        }
        result["steps"].append(step2)
        if rc2 is not None and rc2 != 0:
            result["error"] = f"Issue Command Start thất bại: rc={rc2} — {rc2_desc}"
            print(f"[START] ✗ Issue Command thất bại: rc={rc2}")
            return result
        print(f"[START] ✓ Lệnh START gửi xong (rc={rc2}), chờ xác nhận...")

        # --- Bước 3: Poll trạng thái 10 lần x 500ms theo tài liệu LCR.iQ ---
        print("[START] Bước 3: Theo dõi trạng thái (0x28), tối đa 10 lần x 500ms...")
        MAX_POLLS = 10
        POLL_MS   = 0.5

        for poll_num in range(1, MAX_POLLS + 1):
            time.sleep(POLL_MS)
            status_info = self.get_delivery_status()
            if status_info is None:
                print(f"[START] Poll {poll_num}: không đọc được trạng thái")
                continue

            _, _, del_status, del_code = status_info
            is_active   = bool(del_code   & DEL_CODE_DELIVERY_ACTIVE)
            is_begin    = bool(del_code   & DEL_CODE_BEGIN_DELIVERY)
            is_queued   = bool(del_code   & DEL_CODE_QUEUED)
            preset_err  = bool(del_status & DEL_STATUS_PRESET_ERROR)
            printer_err = bool(del_status & DEL_STATUS_PRINTER_ERROR)
            ticket_pend = bool(del_code   & DEL_CODE_TICKET_PENDING)

            print(f"[START] Poll {poll_num:02d}: delCode=0x{del_code:04X} delStatus=0x{del_status:04X} "
                  f"| active={is_active} begin={is_begin} queued={is_queued}")

            poll_step = {
                "step": f"poll_status_{poll_num}",
                "del_code_hex": f"0x{del_code:04X}",
                "del_status_hex": f"0x{del_status:04X}",
                "delivery_active": is_active,
                "delivery_beginning": is_begin,
                "delivery_queued": is_queued,
                "preset_error": preset_err,
                "printer_error": printer_err,
                "ticket_pending": ticket_pend,
            }
            result["steps"].append(poll_step)

            # Kiểm tra lỗi cứng ngay lập tức
            if preset_err:
                result["error"] = "Lỗi Preset (bit 0x1000) — kiểm tra lại giá trị preset"
                result["delivery_state"] = "PRESET_ERROR"
                print("[START] ✗ Lỗi Preset")
                return result
            if printer_err:
                # Bỏ qua — chưa có máy in, hệ thống vẫn chạy bình thường
                result.setdefault("warnings", []).append("Máy in offline (bit 0x4000) — bỏ qua")
                print("[START] ⚠ Máy in offline — bỏ qua")
            if ticket_pend:
                # Bỏ qua — chưa có máy in nên vé cũ không thể in được, không block start
                result.setdefault("warnings", []).append("Vé cũ chưa in (bit 0x0001) — bỏ qua vì chưa có máy in")
                print("[START] ⚠ Vé cũ chưa in — bỏ qua")

            if is_active:
                result["success"] = True
                result["delivery_state"] = "ACTIVE"
                print(f"[START] ✓ Mẻ bắt đầu thành công! (xác nhận ở poll {poll_num})")
                return result

            if is_queued:
                result["delivery_state"] = "QUEUED"
                print(f"[START] ⏳ Mẻ đang chờ hàng đợi... (poll {poll_num})")
            elif is_begin:
                result["delivery_state"] = "BEGINNING"
                print(f"[START] ⏳ Mẻ đang khởi động... (poll {poll_num})")

        # Hết vòng lặp mà chưa active
        if not result.get("success") and not result.get("error"):
            result["error"] = "Timeout: Mẻ chưa Active sau 5 giây. Kiểm tra thiết bị."
            result["delivery_state"] = result.get("delivery_state", "UNKNOWN")
            print("[START] ⚠ Timeout chờ mẻ active")

        return result

    def stop_delivery(self) -> dict:
        """
        Dừng mẻ (Stop Delivery) trên thiết bị LCR.iQ.

        Quy trình đúng theo tài liệu:
          1. Kiểm tra Get Delivery Status (0x28) — xác nhận mẻ đang chạy (DELIVERY_ACTIVE)
          2. Nếu đang chạy → gửi Issue Command STOP (0x24 / cmd=0x01)
          3. Xác nhận DELIVERY_ACTIVE đã tắt sau khi stop
        """
        result = {"success": False, "steps": []}

        # --- Bước 1: Kiểm tra trạng thái DELIVERY_ACTIVE trước khi stop ---
        print("[STOP] Bước 1: Kiểm tra trạng thái giao hàng (0x28)...")
        status_info = self.get_delivery_status()
        if status_info is None:
            result["error"] = "Không đọc được trạng thái thiết bị (Get Delivery Status thất bại)"
            return result

        _, _, del_status, del_code = status_info
        is_active = bool(del_code & DEL_CODE_DELIVERY_ACTIVE)
        is_queued = bool(del_code & DEL_CODE_QUEUED)
        is_begin  = bool(del_code & DEL_CODE_BEGIN_DELIVERY)

        pre_check_step = {
            "step": "pre_check_status",
            "del_code_hex": f"0x{del_code:04X}",
            "del_status_hex": f"0x{del_status:04X}",
            "delivery_active": is_active,
            "delivery_queued": is_queued,
            "delivery_beginning": is_begin,
        }
        result["steps"].append(pre_check_step)
        print(f"[STOP] delCode=0x{del_code:04X} delStatus=0x{del_status:04X} | active={is_active} queued={is_queued}")

        if not is_active and not is_queued and not is_begin:
            result["error"] = "Không có mẻ nào đang chạy (DELIVERY_ACTIVE=0, QUEUED=0)"
            result["hint"]  = "Thiết bị không trong mẻ giao hàng. Hãy Start trước."
            result["delivery_state"] = "IDLE"
            print("[STOP] ⚠ Không có mẻ đang chạy, hủy Stop")
            return result

        # --- Bước 2: Gửi Issue Command PAUSE (0x24, 0x01) ---
        # cmd=0x01: Tạm dừng dòng chảy, thiết bị bật bit DEL_STATUS_STOP_REQUEST (0x0200)
        print("[STOP] Bước 2: Issue Command PAUSE (0x24 / cmd=0x01)")
        payload = self.send_command(bytes([0x24, 0x01]))
        if payload:
            print(f"[STOP] Raw payload ({len(payload)} bytes): {payload.hex(' ')}")
        else:
            print("[STOP] Payload rỗng / None")

        rc = payload[0] if payload else None
        dev_st = payload[1] if (payload and len(payload) >= 2) else None
        rc_desc = get_rc_description(rc)

        # rc=0   : lệnh được chấp nhận ngay
        # rc=0x26: lệnh được đưa vào hàng đợi (queued) — vẫn hợp lệ, không phải lỗi!
        accepted = rc in (0, 0x26)
        stop_step = {
            "step": "issue_command_pause",
            "msg_id": "0x24",
            "command": "0x01",
            "rc": rc,
            "rc_hex": f"0x{rc:02X}" if rc is not None else None,
            "rc_description": rc_desc,
            "rc_queued": rc == 0x26,
            "dev_status": dev_st,
        }
        result["steps"].append(stop_step)
        result["rc"] = rc
        result["rc_description"] = rc_desc

        if not accepted:
            result["error"] = f"Lệnh Stop thất bại: rc={rc} (0x{rc:02X}) — {rc_desc}"
            print(f"[STOP] ✗ rc={rc}: {rc_desc}")
            return result

        if rc == 0x26:
            print("[STOP] ⏳ Lệnh được xếp hàng đợi (rc=0x26 = queued), đang chờ xác nhận...")
        else:
            print("[STOP] ✓ Lệnh được chấp nhận ngay (rc=0), đang xác nhận...")

        # --- Bước 3: Xác nhận thiết bị đã dừng qua bit STOP_REQUEST (0x0200) ---
        # Poll tối đa 6 lần x 500ms = 3 giây
        confirmed = False
        for verify_num in range(1, 7):
            time.sleep(0.5)
            verify_info = self.get_delivery_status()
            if verify_info is None:
                continue
            _, _, v_del_status, v_del_code = verify_info
            still_active  = bool(v_del_code   & DEL_CODE_DELIVERY_ACTIVE)
            stop_req_bit  = bool(v_del_status & DEL_STATUS_STOP_REQUEST)   # 0x0200
            end_req_bit   = bool(v_del_status & DEL_STATUS_END_REQUEST)    # 0x0400

            print(f"[STOP] Verify {verify_num:02d}: delCode=0x{v_del_code:04X} delStatus=0x{v_del_status:04X} "
                  f"| active={still_active} stop_req={stop_req_bit}")

            verify_step = {
                "step": f"verify_{verify_num}",
                "del_code_hex": f"0x{v_del_code:04X}",
                "del_status_hex": f"0x{v_del_status:04X}",
                "delivery_active": still_active,
                "stop_request_bit": stop_req_bit,
                "end_request_bit": end_req_bit,
                "preset_reached": bool(v_del_status & DEL_STATUS_PRESET_REACHED),
            }
            result["steps"].append(verify_step)

            # Thành công khi: bit STOP_REQUEST bật, hoặc DELIVERY_ACTIVE đã tắt
            if stop_req_bit or not still_active:
                confirmed = True
                print(f"[STOP] ✓ Xác nhận dừng: stop_req={stop_req_bit}, active={still_active}")
                break

        result["success"] = confirmed
        result["delivery_state"] = "PAUSED" if confirmed else "UNKNOWN"
        if confirmed:
            print("[STOP] ✓ Mẻ đã tạm dừng thành công!")
        else:
            result["error"] = "Timeout: Không xác nhận được trạng thái dừng sau 3 giây"
            print("[STOP] ⚠ Timeout xác nhận stop")
        return result

    def end_delivery(self) -> dict:
        """
        Kết thúc mẻ hoàn toàn (End Delivery) trên thiết bị LCR.iQ.
        Issue Command (Msg 0x24, Command 0x02) — dừng mẻ và tiến hành in vé.
        Xác nhận qua bit DEL_STATUS_END_REQUEST (0x0400).
        rc=0x26 (queued) được chấp nhận là hợp lệ.
        """
        result = {"success": False, "steps": []}

        # Kiểm tra trước
        print("[END] Bước 1: Kiểm tra trạng thái (0x28)...")
        status_info = self.get_delivery_status()
        if status_info is None:
            result["error"] = "Không đọc được trạng thái thiết bị"
            return result

        _, _, del_status, del_code = status_info
        is_active = bool(del_code & DEL_CODE_DELIVERY_ACTIVE)
        is_queued = bool(del_code & DEL_CODE_QUEUED)
        is_begin  = bool(del_code & DEL_CODE_BEGIN_DELIVERY)
        pre_step = {
            "step": "pre_check_status",
            "del_code_hex": f"0x{del_code:04X}",
            "del_status_hex": f"0x{del_status:04X}",
            "delivery_active": is_active,
        }
        result["steps"].append(pre_step)
        print(f"[END] delCode=0x{del_code:04X} | active={is_active} queued={is_queued}")

        if not is_active and not is_queued and not is_begin:
            result["error"] = "Không có mẻ nào đang chạy để kết thúc"
            result["delivery_state"] = "IDLE"
            return result

        # Gửi lệnh End (cmd=0x02)
        print("[END] Bước 2: Issue Command END (0x24 / cmd=0x02)")
        payload = self.send_command(bytes([0x24, 0x02]))
        if payload:
            print(f"[END] Raw payload ({len(payload)} bytes): {payload.hex(' ')}")

        rc = payload[0] if payload else None
        rc_desc = get_rc_description(rc)
        accepted = rc in (0, 0x26)
        end_step = {
            "step": "issue_command_end",
            "msg_id": "0x24",
            "command": "0x02",
            "rc": rc,
            "rc_hex": f"0x{rc:02X}" if rc is not None else None,
            "rc_description": rc_desc,
            "rc_queued": rc == 0x26,
        }
        result["steps"].append(end_step)
        result["rc"] = rc
        result["rc_description"] = rc_desc

        if not accepted:
            result["error"] = f"Lệnh End thất bại: rc={rc} (0x{rc:02X}) — {rc_desc}"
            print(f"[END] ✗ rc={rc}")
            return result
        print(f"[END] ✓ Lệnh End được chấp nhận (rc={rc}), đang xác nhận...")

        # Xác nhận qua bit END_REQUEST (0x0400)
        confirmed = False
        for verify_num in range(1, 7):
            time.sleep(0.5)
            vi = self.get_delivery_status()
            if vi is None:
                continue
            _, _, v_ds, v_dc = vi
            end_bit   = bool(v_ds & DEL_STATUS_END_REQUEST)
            active    = bool(v_dc & DEL_CODE_DELIVERY_ACTIVE)
            print(f"[END] Verify {verify_num}: delStatus=0x{v_ds:04X} | end_req={end_bit} active={active}")
            result["steps"].append({
                "step": f"verify_{verify_num}",
                "del_code_hex": f"0x{v_dc:04X}",
                "del_status_hex": f"0x{v_ds:04X}",
                "end_request_bit": end_bit,
                "delivery_active": active,
            })
            if end_bit or not active:
                confirmed = True
                print(f"[END] ✓ Xác nhận kết thúc mẻ thành công")
                break

        result["success"] = confirmed
        result["delivery_state"] = "ENDED" if confirmed else "UNKNOWN"
        if not confirmed:
            result["error"] = "Timeout: Không xác nhận được kết thúc mẻ sau 3 giây"
            print("[END] ⚠ Timeout xác nhận end")
        return result

# ==========================================
# HTTP API SERVER FOR REACTJS
# ==========================================

API_HOST = "0.0.0.0"
API_PORT = 5000
POLL_INTERVAL_SECONDS = 1.0
REACT_ORIGIN = "http://localhost:5173"

latest_data = {
    "connected": False,
    "last_updated": None,
    "device": {},
    "error": None,
}

poll_thread = None
poll_stop_event = threading.Event()
poll_lock = threading.Lock()

# Tham chiếu đến LCClient đang hoạt động (dùng cho các lệnh điều khiển từ HTTP API)
active_lcr_client = None
active_lcr_lock = threading.Lock()


def update_latest_data(device_data=None, error=None, connected=None):
    with poll_lock:
        if connected is not None:
            latest_data["connected"] = connected
        if error is not None:
            latest_data["error"] = str(error)
        if device_data is not None:
            latest_data["device"] = device_data
            latest_data["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def collect_device_snapshot(lcr: LCClient) -> dict:
    def read_field(field_id, fmt):
        rc, dev_status, raw = lcr.get_extended_field(field_id)
        if rc != 0 or raw is None or len(raw) < struct.calcsize(fmt):
            return None
        return struct.unpack(fmt, raw)[0]

    def scale_volume(value):
        return None if value is None else value * 100

    snapshot = {
        "flow_rate": read_field(4, ">i"),
        "gross_volume": scale_volume(read_field(2, ">i")),
        "net_volume": scale_volume(read_field(3, ">i")),
        "temperature": read_field(7, ">f"),
    }

    status_info = lcr.get_delivery_status()
    if status_info:
        rc, dev_stat, del_stat, del_code = status_info
        snapshot["delivery_status"] = {
            "return_code": rc,
            "device_status": dev_stat,
            "status_word": del_stat,
            "code_word": del_code,
        }
    else:
        snapshot["delivery_status"] = None

    snapshot["recent_transactions"] = lcr.get_transaction_records(5)
    snapshot["last_transaction"] = snapshot["recent_transactions"][0] if snapshot["recent_transactions"] else None
    return snapshot


def poller_loop():
    global active_lcr_client
    lcr = None
    first_connection = True
    while not poll_stop_event.is_set():
        try:
            if lcr is None:
                lcr = LCClient(IP_ADDRESS, PORT, TO_NODE, FROM_NODE)
                lcr.connect()
                with active_lcr_lock:
                    active_lcr_client = lcr
                update_latest_data(connected=True, error=None)
                first_connection = True

            if first_connection:
                lcr.send_command(bytes([0x00]), sync=True)
                first_connection = False
                time.sleep(0.2)

            device_snapshot = collect_device_snapshot(lcr)
            update_latest_data(device_snapshot, error=None, connected=True)

        except Exception as exc:
            update_latest_data(error=exc, connected=False)
            if lcr is not None:
                try:
                    lcr.disconnect()
                except Exception:
                    pass
                lcr = None
                with active_lcr_lock:
                    active_lcr_client = None
            time.sleep(2.0)

        poll_stop_event.wait(POLL_INTERVAL_SECONDS)

    if lcr is not None:
        try:
            lcr.disconnect()
        except Exception:
            pass
    with active_lcr_lock:
        active_lcr_client = None
    update_latest_data(connected=False)


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class ApiHandler(http.server.BaseHTTPRequestHandler):
    def _send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", REACT_ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _json_response(self, data, status_code=200):
        content = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status_code)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        try:
            self.wfile.write(content)
        except (ConnectionAbortedError, BrokenPipeError, OSError):
            pass  # Client đóng kết nối trước khi nhận xong — bỏ qua

    def do_OPTIONS(self):
        self.send_response(204)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self):
        # --- Trạng thái poll ---
        if self.path in ("/api/status", "/api/status/", "/api/data"):
            with poll_lock:
                self._json_response(latest_data)
            return

        # --- Kết nối / Ngắt kết nối qua GET ---
        if self.path in ("/api/connect", "/api/connect/"):
            self._start_polling()
            with poll_lock:
                self._json_response({
                    "message": "Polling started",
                    "connected": latest_data["connected"],
                    "device": latest_data["device"],
                    "last_updated": latest_data["last_updated"],
                    "error": latest_data["error"],
                })
            return

        if self.path in ("/api/disconnect", "/api/disconnect/"):
            self._stop_polling()
            with poll_lock:
                self._json_response({"message": "Polling stopped", "connected": latest_data["connected"]})
            return

         # --- Giao dịch ---
        if self.path.startswith("/api/transactions"):
            with active_lcr_lock:
                lcr = active_lcr_client
            if lcr is None:
                self._json_response({"success": False, "error": "Chưa kết nối thiết bị."}, status_code=400)
                return
            try:
                # 1. Lấy trạng thái mẻ hàng (Lệnh 28h)
                status = lcr.get_delivery_status()
                # get_delivery_status() trả về tuple (rc, dev_status, del_status, del_code)
                del_code = status[3] if (status and len(status) > 3) else 0
                has_new_tx = bool(del_code & 0x8000) # Bit 0x8000: Giao dịch đã lưu vào NV memory

                # 2. Xử lý tham số query để duyệt hàng đợi
                parsed = urllib.parse.urlparse(self.path)
                query = urllib.parse.parse_qs(parsed.query)
                delete_param = query.get("delete", ["0"])
                auto_delete = delete_param[0].lower() in ("1", "true", "yes")

                # 3. Lấy danh sách giao dịch qua lệnh Get Transaction Record (2Ah)
                txs = lcr.get_all_transactions(max_count=50, auto_delete=auto_delete)

                # 4. Lấy chi tiết mẻ cuối qua lệnh Get Field Data (20h/40h)
                last_fields = lcr.get_last_delivery_fields()

                self._json_response({
                    "success": True,
                    "has_new_saved": has_new_tx,
                    "count": len(txs),
                    "transactions": txs,
                    "last_delivery": {
                        "product_id": last_fields.get("product_id"),
                        "sale_number": last_fields.get("sale_number"),
                        "start_time": last_fields.get("start_time"),
                        "finish_time": last_fields.get("finish_time"),
                        "gross_qty": last_fields.get("last_gross_qty"),
                        "net_qty": last_fields.get("last_net_qty"),
                    },
                    "message": "Cập nhật dữ liệu thành công."
                })
            except Exception as exc:
                self._json_response({"success": False, "error": str(exc)}, status_code=500)
            return

        # --- Vé (Ticket Lines) ---
        if self.path.startswith("/api/ticket"):
            with active_lcr_lock:
                lcr = active_lcr_client
            if lcr is None:
                self._json_response({"success": False, "error": "Chưa kết nối thiết bị."}, status_code=400)
                return
            try:
                lines = lcr.get_ticket_lines()
                self._json_response({
                    "success": True,
                    "line_count": len(lines),
                    "ticket_text": "\n".join(lines),
                    "lines": lines,
                })
            except Exception as exc:
                self._json_response({"success": False, "error": str(exc)}, status_code=500)
            return

        self.send_response(404)
        self._send_cors_headers()
        self.end_headers()

    def do_POST(self):
        if self.path == "/api/connect":
            self._start_polling()
            with poll_lock:
                self._json_response({"message": "Polling started", "connected": latest_data["connected"], "device": latest_data["device"]})
            return

        if self.path == "/api/disconnect":
            self._stop_polling()
            with poll_lock:
                self._json_response({"message": "Polling stopped", "connected": latest_data["connected"]})
            return

        if self.path == "/api/start":
            # Đọc body JSON
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                params = json.loads(body)
            except Exception:
                params = {}

            preset_volume = int(params.get("preset_volume", 0))
            preset_field  = int(params.get("preset_field", 5))  # 5=Gross, 6=Net

            with active_lcr_lock:
                lcr = active_lcr_client

            if lcr is None:
                self._json_response(
                    {"success": False, "error": "Chưa kết nối thiết bị. Gọi /api/connect trước."},
                    status_code=400,
                )
                return

            try:
                result = lcr.start_delivery(preset_volume, preset_field)
                self._json_response(result)
            except Exception as exc:
                self._json_response({"success": False, "error": str(exc)}, status_code=500)
            return

        if self.path == "/api/stop":
            with active_lcr_lock:
                lcr = active_lcr_client

            if lcr is None:
                self._json_response(
                    {"success": False, "error": "Chưa kết nối thiết bị. Gọi /api/connect trước."},
                    status_code=400,
                )
                return

            try:
                result = lcr.stop_delivery()
                self._json_response(result)
            except Exception as exc:
                self._json_response({"success": False, "error": str(exc)}, status_code=500)
            return

        if self.path == "/api/end":
            with active_lcr_lock:
                lcr = active_lcr_client

            if lcr is None:
                self._json_response(
                    {"success": False, "error": "Chưa kết nối thiết bị. Gọi /api/connect trước."},
                    status_code=400,
                )
                return

            try:
                result = lcr.end_delivery()
                self._json_response(result)
            except Exception as exc:
                self._json_response({"success": False, "error": str(exc)}, status_code=500)
            return

        self.send_response(404)
        self._send_cors_headers()
        self.end_headers()

    def log_message(self, format, *args):
        return

    def _start_polling(self):
        global poll_thread
        if poll_thread is None or not poll_thread.is_alive():
            poll_stop_event.clear()
            poll_thread = threading.Thread(target=poller_loop, daemon=True)
            poll_thread.start()

    def _stop_polling(self):
        poll_stop_event.set()
        if poll_thread is not None:
            poll_thread.join(timeout=3.0)


def run_server():
    server = ThreadedHTTPServer((API_HOST, API_PORT), ApiHandler)
    print(f"[*] API server running http://{API_HOST}:{API_PORT}")
    print(f"[*] React can fetch from {REACT_ORIGIN}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    print("[*] Khởi chạy LCR.iQ API server")
    print("[*] Gọi POST /api/connect để bắt đầu polling thiết bị")
    run_server()