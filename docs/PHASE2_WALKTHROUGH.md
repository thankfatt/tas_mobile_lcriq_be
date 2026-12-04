# Phase 2 – Hướng dẫn đọc code LCP Protocol và TCP Client

Tài liệu này giải thích những module vừa được tạo trong Phase 2. Mục tiêu là giúp người có nền tảng Java/Spring Boot hiểu luồng Python và biết vì sao từng module tồn tại.

## 1. Cấu trúc code

```text
lcp/
├── protocol.py       # Quy tắc LCP: CRC, escape, frame model, encode
├── stream_parser.py  # Tách frame từ luồng TCP liên tục
├── client.py         # TCP socket và request/response
├── exceptions.py     # Các exception theo từng loại lỗi
└── __init__.py       # Public exports của package
```

Có thể liên hệ gần đúng với Java/Spring Boot như sau:

| Python module/khái niệm | Liên hệ Java gần đúng | Vai trò |
|---|---|---|
| `protocol.py` | Utility/protocol codec | Encode/decode dữ liệu giao thức |
| `stream_parser.py` | Network decoder trong Netty | Chuyển byte stream thành message |
| `client.py` | TCP client/service | Quản lý kết nối và request/response |
| `exceptions.py` | Custom RuntimeException | Phân loại lỗi để tầng trên xử lý |
| `@dataclass` | Java record/POJO bất biến | Lưu dữ liệu frame/response |
| `self` | `this` | Tham chiếu instance hiện tại |
| `with lock:` | `lock.lock(); try/finally unlock` | Bảo vệ vùng code dùng chung |
| `with client:` | `try-with-resources` | Đảm bảo đóng socket khi thoát block |

Đây là các điểm tương đồng về mục đích, không phải hai ngôn ngữ có cơ chế giống hệt nhau.

## 2. LCP frame có dạng gì?

Theo tài liệu LCP Revision L, trang 3, một message có dạng:

```text
~~ <to> <from> <status> <len> <data...> <crc0> <crc1>
```

| Trường | Ý nghĩa |
|---|---|
| `~~` | Hai byte đồng bộ `0x7E 0x7E` |
| `to` | Địa chỉ thiết bị nhận |
| `from` | Địa chỉ thiết bị gửi |
| `status` | Message ID bit, Sync bit và các cờ điều khiển/trạng thái |
| `len` | Số byte payload sau khi unescape |
| `data` | Message ID và dữ liệu đặc thù của command |
| `crc0` | CRC low byte |
| `crc1` | CRC high byte |

Mỗi byte là một giá trị 0–255. Python dùng `bytes` để biểu diễn chuỗi byte nhị phân. Không nên dùng `str` cho LCP payload vì `str` là văn bản Unicode, không phải mảng byte thô.

### Java so với Python

```java
byte[] payload = new byte[] { 0x28 };
```

Tương đương trong Python:

```python
payload = bytes([0x28])
```

Khi dùng `struct.pack()` ở code cũ, `>` có nghĩa là Big-Endian. Ví dụ `struct.pack(">H", 4)` tạo hai byte `00 04`.

## 3. Escape và unescape

Tài liệu trang 4 quy định byte `0x7E` phải truyền thành `ESC 0x7E`; byte `ESC 0x1B` phải truyền thành `ESC ESC`.

Ví dụ:

```text
Byte gốc 0x7E  ->  byte truyền 0x1B 0x7E
Byte gốc 0x1B  ->  byte truyền 0x1B 0x1B
```

Trong `protocol.py`:

- `escape_byte()` mã hóa một byte.
- `unescape_bytes()` giải mã một đoạn byte đã hoàn chỉnh.
- `build_lcp_message()` đóng gói cả frame.

`unescape_bytes()` phù hợp với dữ liệu hoàn chỉnh. Khi nhận TCP từng phần, không được gọi hàm này trên từng chunk riêng lẻ: ESC có thể nằm ở byte cuối chunk và byte được escape chỉ đến trong lần `recv()` sau. `stream_parser.py` xử lý trường hợp này bằng cách giữ fragment chưa đủ.

## 4. CRC16 LCP

Tài liệu trang 4 nêu polynomial `0x1021`. Code C mẫu trang 6 đặt CRC seed là `0x7E7E`, tương ứng trạng thái sau khi đưa hai byte đồng bộ `~~` vào CRC.

Điểm dễ sai nhất: theo `LCPAppendByte()` ở trang 7, nếu cần escape byte, chương trình đưa byte ESC được chèn vào CRC trước, sau đó đưa byte gốc vào CRC. Vì vậy, CRC của header/data phải tính trên byte truyền thực tế, không phải chuỗi byte đã unescape.

Ví dụ test vector đã đối chiếu bằng một bản port C độc lập theo thuật toán trong tài liệu:

```text
Input:
  to=FA, from=FE, status=01, data=1B 7E

Wire frame:
  7E 7E FA FE 01 02 1B 1B 1B 7E CD 00

CRC:
  0x00CD (low byte CD trước, high byte 00 sau)
```

Các hàm liên quan:

- `_update_crc()`: cập nhật một byte vào CRC.
- `calculate_crc16()`: lặp qua chuỗi byte.
- `build_lcp_message()`: chỉ tính CRC trên header/data đã escape; CRC bytes tự escape nhưng không tham gia CRC.

## 5. Vì sao cần TCP stream parser?

TCP là byte stream. TCP không bảo đảm:

- Một lần `recv()` nhận đủ một LCP frame.
- Một lần `recv()` chỉ chứa một LCP frame.
- Một escape sequence luôn nằm trọn trong một lần `recv()`.

Do đó `recv(1024)` không có nghĩa là “nhận một message tối đa 1024 byte”. Nó chỉ có nghĩa là lấy tối đa 1024 byte hiện có từ socket.

`LCPStreamParser.feed(chunk)` thực hiện:

1. Nối chunk mới vào buffer nội bộ.
2. Tìm hai byte sync `~~`.
3. Bỏ phần rác nằm trước sync header.
4. Unescape dần từng byte, vẫn giữ lại ESC nếu byte kế tiếp chưa đến.
5. Khi giải mã đủ 4 byte header, lấy trường `len`.
6. Chờ đủ `len` byte data và 2 byte CRC.
7. Tính lại CRC trên byte wire của header/data.
8. Trả về `LCPFrame` nếu CRC khớp.
9. Tiếp tục kiểm tra buffer để lấy thêm frame nếu có.

`LCPFrame` là `@dataclass(frozen=True, slots=True)`. `frozen=True` ngăn thay đổi thuộc tính sau khi tạo object; đây là lựa chọn phù hợp cho một frame đã nhận và đã xác thực.

## 6. TCP client hoạt động thế nào?

`LCPClient` thực hiện một request/response hoàn chỉnh:

```text
LCPClient.send_command(data)
        |
        v
Kiểm tra socket và trạng thái session
        |
        v
build_lcp_message(...)
        |
        v
socket.sendall(packet)
        |
        v
_receive_frame()
        |
        v
LCPStreamParser.feed(recv_chunk)
        |
        v
_validate_response(frame)
        |
        v
LCPResponse
```

Các method quan trọng:

- `connect()`: mở TCP connection và reset sequence/session state.
- `synchronize()`: gửi payload `0x00` với Sync bit. Cần gọi một lần cho mỗi TCP session mới.
- `send_command(data)`: gửi command thường, tự toggle Message Identifier bit.
- `disconnect()`: đóng socket và xóa buffer dang dở.
- `check_delayed_request()`: gửi Message ID `0x7D`.
- `abort_delayed_request()`: gửi Message ID `0x7E`.

### Sequence bit

Tài liệu trang 3 nói Message Identifier bit luân phiên 0 và 1. Khi dùng Sync bit, target lưu Message Identifier bit; message thường tiếp theo phải bỏ Sync bit và toggle identifier.

Client khởi tạo sequence về 0 cho TCP session mới. `synchronize()` gửi status `0x02`, sau đó command thường đầu tiên dùng Message Identifier `1`.

### Lock

`threading.RLock` giữ vùng gửi packet và đọc response thành một thao tác tuần tự. Nếu không có lock, hai thread có thể gửi hai request trước khi response đầu tiên được đọc, khiến response bị ghép nhầm với request.

So sánh với Java:

```java
lock.lock();
try {
    sendRequest();
    readResponse();
} finally {
    lock.unlock();
}
```

Python:

```python
with self._command_lock:
    sock.sendall(packet)
    frame = self._receive_frame(sock)
```

Lock trong Phase 2 chỉ tuần tự hóa packet-level request/response. Lock bao trùm toàn bộ business workflow (ví dụ Set Preset + Start + verify) sẽ được thiết kế trong service layer ở Phase 4.

## 7. BUSY, delayed request và abort

Status byte theo trang 3 có các response flags:

| Bit | Ý nghĩa response |
|---|---|
| 7 | Đây là response |
| 2 | Busy – slave chưa thể trả kết quả cuối |
| 3 | Request Aborted |
| 4 | No Request Active |
| 5 | Buffer Overrun |
| 6 | Not Supported |

`LCPStatus` cung cấp property để đọc từng bit. `LCPClient` chuyển các cờ lỗi thành exception cụ thể.

Tài liệu trang 24 cũng mô tả các message tương thích ngược:

- `0x7D`: Check Request – hỏi kết quả request trước đó.
- `0x7E`: Abort Request – yêu cầu hủy request trước đó.

Tài liệu nói có thể sử dụng các status bits hoặc hai message ID này; hai message ID tiếp tục được hỗ trợ vì một số thiết bị cũ có thể không hỗ trợ các status bits mới. Implementation Phase 2 sử dụng message ID `0x7D`/`0x7E` để thực hiện hai hành động tường minh.

Khi nhận BUSY, client đánh dấu delayed request đang pending và từ chối command thông thường tiếp theo. Lập trình viên phải check hoặc abort trước khi gửi command khác. Client không tự retry command ban đầu.

## 8. Vì sao cần UNKNOWN command outcome?

Ví dụ:

1. Backend gửi Start Delivery.
2. Thiết bị nhận và thực thi Start.
3. Response bị mất do mạng bị ngắt.
4. Backend bị timeout.

Backend không thể phân biệt “thiết bị chưa nhận command” và “thiết bị đã thực thi nhưng response bị mất”. Vì vậy client ném `CommandOutcomeUnknownError`, đóng socket và không gửi lại command.

Sau reconnect, tầng service phải đọc Delivery Status để biết trạng thái thực tế. Đây là lý do `sendall()` thành công không được coi là command thành công.

## 9. Exceptions

| Exception | Ý nghĩa | Hướng xử lý ở tầng trên |
|---|---|---|
| `LCPConnectionError` | Chưa kết nối hoặc TCP connection lỗi | Kiểm tra/reconnect |
| `LCPTimeoutError` | Timeout khi connect | Có thể thử kết nối lại |
| `ConnectionClosedError` | Thiết bị đóng socket | Reconnect và refresh state |
| `FrameChecksumError` | CRC không hợp lệ | Không tin response |
| `ResponseValidationError` | Sai địa chỉ/type/sequence | Không tin response |
| `DeviceBusyError` | Request delayed | Check/abort theo quy trình |
| `CommandOutcomeUnknownError` | Không xác định command đã thực thi chưa | Không retry mù; đọc lại trạng thái thiết bị |
| `CommandNotSupportedError` | Thiết bị không hỗ trợ command | Kiểm tra model/firmware |

## 10. Cách chạy test

```bash
pip install -r requirements.txt
pytest tests/unit -v
```

Test dùng `socket.socketpair()` để tạo hai đầu TCP-like socket cục bộ trên môi trường test. Không cần thiết bị LCR.iQ vật lý.

Các test bao phủ:

- CRC vector thường và vector có ESC.
- Encode/decode frame.
- CRC lỗi.
- Escape sequence lỗi.
- Partial sync/escape/TCP response.
- Nhiều frame trong một TCP chunk.
- Giới hạn payload/frame.
- Sync bit và sequence toggle.
- BUSY, Check Request và Abort Request.
- Timeout sau khi gửi command dẫn đến UNKNOWN.

## 11. Những việc Phase 2 chưa giải quyết

- Chưa chạy kiểm thử với model/firmware LCR.iQ thật.
- Chưa có Fake LCR.iQ server; thuộc Phase 3.
- Chưa refactor `lcp_reader.py` để dùng `LCPClient`; sẽ tích hợp trong Phase 4/5 sau khi simulator kiểm chứng protocol.
- Chưa triển khai reconnect worker, exponential backoff và state recovery; thuộc Phase 6.
- Chưa quản lý command idempotency hoặc lưu command journal bền vững.
- Chưa triển khai service-level lock bao trùm chuỗi nghiệp vụ Start/Stop/End.
