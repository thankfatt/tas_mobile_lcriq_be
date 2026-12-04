# Hướng dẫn học Phase 3 – Fake LCR.iQ Simulator

Tài liệu này dành cho người đã biết Java/Spring Boot nhưng mới học Python. Mục tiêu là hiểu cách một TCP server giả lập thiết bị giao tiếp với `LCPClient` của Phase 2.

## 1. Sơ đồ chạy chương trình

```text
LCPClient (Phase 2)
      |
      | TCP socket: bytes
      v
FakeLCRServer (simulator/server.py)
      |
      | LCPStreamParser.feed(chunk)
      v
LCP Request Frame
      |
      | dispatch(request_data)
      v
DeviceState (simulator/state.py)
      |
      | response payload + status flags
      v
build_lcp_message(...)
      |
      | TCP response bytes
      v
LCPClient nhận, parse và validate response
```

Tương tự Java/Spring Boot ở mức tổ chức trách nhiệm:

- `server.py`: gần với tầng network adapter/controller, nhưng là TCP server chứ không phải HTTP controller.
- `state.py`: gần với domain model + in-memory repository đơn giản.
- `faults.py`: thành phần test hỗ trợ giả lập lỗi.
- `lcp/`: tầng protocol/transport dùng chung.

## 2. Những cú pháp Python cần biết

| Python | Liên hệ Java | Ý nghĩa ở project |
|---|---|---|
| `class` | `class` | Khai báo type |
| `def` | method | Khai báo function |
| `self` | `this` | Truy cập field/method của object |
| `__init__` | constructor | Khởi tạo object |
| `bytes` | `byte[]` (gần nhất) | Dữ liệu nhị phân bất biến |
| `bytearray` | `ByteBuffer`/mảng mutable | Dữ liệu byte có thể sửa |
| `dataclass` | `record`/POJO có boilerplate tự sinh | Lưu cấu hình/transaction |
| `with` | `try-with-resources` / lock scope | Quản lý tài nguyên hoặc lock |
| `threading.Lock` | `ReentrantLock` ở mức ý tưởng | Chặn truy cập đồng thời |
| `deque` | `ArrayDeque` | Hàng đợi transaction |
| `socketserver` | TCP Server API của Java | Nhận kết nối TCP và chạy handler |
| `struct.pack` | `ByteBuffer.put...` | Đóng số thành byte theo format |
| `struct.unpack` | `ByteBuffer.get...` | Đọc byte thành số |
| `json` | Jackson/Gson | Lưu state sample ra file |

## 3. Đọc `simulator/server.py` trước

### 3.1 `FakeLCRConfig`

Đây là `@dataclass(frozen=True, slots=True)`.

```python
@dataclass(frozen=True, slots=True)
class FakeLCRConfig:
    node_address: int = 250
    product_id: int = 0x02
    product_name: str = "LCR.iQ Sim L"
```

Ý nghĩa:

- `@dataclass`: Python tự tạo constructor và một số method tiện ích.
- `frozen=True`: sau khi tạo config, không cho thay đổi field.
- `slots=True`: object chỉ có những attribute đã khai báo.
- `node_address=250`: node address giả lập, phải khớp `to_node` của client.

So với Java, hãy hình dung một class cấu hình bất biến, tương tự `record`.

### 3.2 `_Server`

```python
class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
```

Nó kế thừa TCP server có hỗ trợ thread. Khi client kết nối, Python tạo handler để đọc dữ liệu từ TCP socket.

- `allow_reuse_address`: hỗ trợ bind lại địa chỉ sau khi server dừng.
- `daemon_threads`: thread handler không giữ process sống khi chương trình kết thúc.
- `connection_guard`: giới hạn một master connection theo mô hình simulator MVP.

### 3.3 `_LCPRequestHandler.handle()`

Đây là phần quan trọng nhất của server.

Luồng:

1. Lấy `owner` – object `FakeLCRServer` đang sở hữu TCP server.
2. Giành `connection_guard`; nếu đã có client master khác thì từ chối session mới.
3. Tạo `LCPStreamParser`.
4. Gọi `recv()` để lấy một chunk bytes.
5. Gọi `parser.feed(chunk)` để lấy frame hoàn chỉnh.
6. Kiểm tra địa chỉ node, message type và Message Identifier.
7. Chuyển payload đến `dispatch()` hoặc xử lý Check/Abort Request.
8. Đóng response LCP và gửi về client.

**Điểm khác Java:** `recv()` không nhận một object Request. Nó chỉ nhận một mảng byte. Vì TCP là stream, một lần `recv()` có thể chứa một phần frame hoặc nhiều frame. Vì vậy parser phải tự xác định boundary bằng `~~`, byte escaping và trường `len`.

### 3.4 `dispatch(request_data)`

Method nhận payload đã được tách khỏi LCP frame. Byte đầu tiên là Message ID.

Ví dụ:

```python
if message_id == 0x28:
    return state.get_delivery_status(), 0
```

`0x28` là Get Delivery Status. `DeviceState` trả về response payload; số `0` thứ hai có nghĩa không bật response status flag đặc biệt.

Method trả về tuple:

```python
(response_payload, response_status_flags)
```

Tuple tương tự một object nhỏ có hai giá trị; caller nhận bằng:

```python
payload, flags = dispatch(data)
```

## 4. Đọc `simulator/state.py`

### 4.1 `DeviceState`

Class này giữ state của thiết bị:

- `delivery_status`: Delivery Status Word.
- `delivery_code`: Delivery Code Word.
- `fields`: dữ liệu các field có thể đọc.
- `transactions`: danh sách transaction cũ nhất trước.
- `current_ticket_lines`: các dòng ticket giả lập.

`DeviceState` dùng `threading.RLock` để nhiều handler/admin action không ghi state cùng lúc.

### 4.2 `get_delivery_status()`

```python
return struct.pack(">BBHH", rc, device_status, delivery_status, delivery_code)
```

Cách đọc format:

- `>`: Big-Endian (byte lớn trước).
- `B`: Unsigned 1-byte integer.
- `H`: Unsigned 2-byte integer.

Tổng response data:

- RC: 1 byte.
- Device Status: 1 byte.
- Delivery Status: 2 bytes.
- Delivery Code: 2 bytes.

Tổng cộng 6 byte như tài liệu trang 19.

Trong Java, bạn có thể nghĩ đến `ByteBuffer.order(ByteOrder.BIG_ENDIAN)`.

### 4.3 `issue_command()`

| Command byte | Ý nghĩa | Mô hình giả lập |
|---|---|---|
| `0x00` | Start | bật Active + Flow |
| `0x01` | Stop/Pause | giữ Active, tắt Flow, bật Stop Request |
| `0x02` | End | tắt Active/Flow, lưu transaction, tạo ticket pending |
| `0x06` | End variant được trang 14 nhắc đến | dùng cùng mô hình End |

Tài liệu xác nhận ý nghĩa các bit trạng thái và command. Timing và hành vi printer thực tế chưa được giả định là giống hệt; xem `README_PHASE3.md` mục giới hạn.

**Hãy nhớ:**

- `DELIVERY_ACTIVE` = mẻ vẫn đang hoạt động.
- `FLOW_ACTIVE` = có dòng chảy.
- Pause có thể làm Flow tắt nhưng Active vẫn bật.

Do đó không được kết luận Delivery đã End chỉ vì Flow Active = false.

### 4.4 `TransactionRecord.to_lcp_payload()`

Method này đóng gói transaction thành bytes theo cấu trúc Message 0x2A.

```python
struct.pack(">fIiiiH6B12s6x", ...)
```

Ký hiệu:

- `f`: IEEE-754 float32.
- `I`: unsigned 32-bit.
- `i`: signed 32-bit.
- `H`: unsigned 16-bit.
- `6B`: sáu unsigned bytes.
- `12s`: chuỗi byte độ dài 12.
- `6x`: sáu byte padding bằng 0.

Tài liệu ghi tổng chiều dài 0x2F nhưng các trường được liệt kê tới 0x29. Sáu byte padding là quyết định của simulator để khớp total length, chưa được xác nhận là nội dung thực của thiết bị.

### 4.5 Persistence JSON

Khi có `state_file`, `_persist_state()`:

1. Chuyển byte field thành chuỗi HEX.
2. Chuyển transaction dataclass thành dictionary.
3. Ghi ra file tạm `.tmp`.
4. Đổi tên file tạm thành file state chính.

Đây là cách giảm nguy cơ file JSON bị ghi dở khi process bị dừng giữa chừng.

JSON persistence chỉ phục vụ simulator; không phải thiết kế database production cho backend thật.

## 5. Đọc `simulator/faults.py`

`FaultController` chứa danh sách lỗi one-shot.

Ví dụ:

```python
server.inject_fault(
    "drop_response",
    command_id=0x24,
    command_byte=0x00,
)
```

Ý nghĩa:

- Chỉ chờ Message ID `0x24` (Issue Command).
- Chỉ áp dụng khi command byte là `0x00` (Start).
- Simulator vẫn xử lý Start trước, nhưng bỏ response.
- Client timeout nên không thể biết Start đã được áp dụng hay chưa.

Đây là kịch bản dùng để test `CommandOutcomeUnknownError`.

## 6. Chạy một luồng đầy đủ từ Python

```python
import struct
from lcp.client import LCPClient
from simulator import DeviceState, FakeLCRServer

state = DeviceState()
server = FakeLCRServer("127.0.0.1", 10000, state=state)
server.start()

client = LCPClient("127.0.0.1", 10000, to_node=250, from_node=254)
client.connect()
client.synchronize()

# Ghi Gross Preset vào field 5: Message 0x21 + field + int32 Big-Endian.
client.send_command(b"\x21\x05" + struct.pack(">i", 1500))

# Start -> Get Delivery Status.
client.send_command(b"\x24\x00")
status = client.send_command(b"\x28")
print("Delivery status:", status.payload.hex(" "))

# Pause: Active giữ nguyên, Flow tắt.
client.send_command(b"\x24\x01")

# End: simulator tạo transaction và ticket pending.
client.send_command(b"\x24\x02")
transaction = client.send_command(b"\x2A")
print("Transaction bytes:", len(transaction.payload))

client.disconnect()
server.stop()
```

## 7. Bài tập dành cho người mới

1. Thay `to_node` của client thành một địa chỉ khác 250. Quan sát vì sao server không trả lời.
2. Đọc payload Message `0x28`, dùng `struct.unpack(">BBHH", payload)` và giải thích từng giá trị.
3. Gửi command Start hai lần với hai Message Identifier khác nhau. Quan sát Sale Number tăng như thế nào.
4. Thử `drop_response` cho Start. Giải thích vì sao client không thể kết luận Start thất bại.
5. Sau End, thử Start lại và đọc Return Code. Tra bảng Return Codes trang 62 để hiểu RC 121.
6. Xóa transaction bằng `0x2B`, sau đó đọc lại ticket pending. Giải thích vì sao hai trạng thái độc lập.

## 8. Lệnh test

```powershell
python -m pytest tests/integration -v
python -m pytest -v
```

Khi test thất bại, đọc tên test trước, sau đó đọc assertion. Test mô tả hành vi mong đợi; source simulator mô tả cách fixture tạo hành vi đó.
