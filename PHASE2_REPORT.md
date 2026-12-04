# Báo cáo hoàn thành Phase 2 – LCP Protocol & TCP Client

## 1. Phạm vi

Đã triển khai tầng LCP protocol và TCP client độc lập. Không chỉnh sửa hai file nguồn gốc `lcp_console.py` và `lcp_reader.py`; không thay đổi HTTP API hoặc business logic trong Phase này.

## 2. File đã tạo

| File | Trách nhiệm | Nội dung chính |
|---|---|---|
| `lcp/protocol.py` | LCP codec | CRC16, escape/unescape, build frame, parse một frame |
| `lcp/stream_parser.py` | TCP framing | Tách frame từ byte stream, hỗ trợ partial read và nhiều frame |
| `lcp/client.py` | TCP/LCP client | Connect, synchronize, send/receive, kiểm tra response, check/abort delayed request |
| `lcp/exceptions.py` | Error model | Connection, timeout, protocol, device flags, UNKNOWN command outcome |
| `lcp/__init__.py` | Public package | Export các class/function dùng bên ngoài |
| `tests/unit/test_protocol.py` | Unit tests | Codec, CRC, escape, parser, length validation |
| `tests/unit/test_client.py` | Unit tests | Socket pair, sequence, partial response, BUSY, timeout, delayed request |
| `docs/PHASE2_WALKTHROUGH.md` | Học Python | Giải thích luồng code và so sánh với Java/Spring Boot |
| `README_PHASE2.md` | Hướng dẫn | Cài đặt và chạy Phase 2 |
| `requirements.txt` | Dependencies | pytest cho test suite |
| `pyproject.toml` | Pytest config | Cấu hình thư mục test và output |

## 3. Thay đổi kỹ thuật chính

### 3.1 CRC và escaping

- CRC khởi tạo `0x7E7E` theo code C mẫu trang 6.
- CRC dùng polynomial `0x1021`.
- CRC tính trên phần header/data ở dạng byte truyền thực tế.
- Byte ESC được chèn trước `0x1B` hoặc `0x7E` cũng được đưa vào phép tính CRC.
- Hai byte CRC không được đưa vào CRC calculation, nhưng vẫn áp dụng escape khi truyền.
- CRC low byte gửi trước high byte.

Đã thêm test vector có ESC byte được đối chiếu bằng một bản port C độc lập theo `LCPAppendByte` và `LCPUpdateCRC` trong tài liệu.

### 3.2 TCP framing

- Không giả định `recv()` trả đủ một frame.
- Parser tìm `~~`, giải escape tăng dần, đọc trường length và chờ đủ payload + CRC.
- Một chunk có thể tạo ra nhiều frame.
- ESC nằm ở cuối một chunk được giữ lại đến lần nhận tiếp theo.
- CRC được kiểm tra trước khi tạo `LCPFrame`.

### 3.3 TCP client

- Dùng `socket.create_connection()` với connect timeout.
- Đặt read timeout cho socket.
- Serialize send + receive qua `threading.RLock`.
- Bắt buộc synchronize mỗi TCP session trước command thông thường.
- Kiểm tra destination/source address, response bit và message identifier.
- Không tự retry command khi mất response.
- Timeout hoặc lỗi sau khi gửi command được biểu diễn bằng `CommandOutcomeUnknownError`.
- Khi nhận BUSY, client đánh dấu delayed request pending và chặn command thông thường cho đến khi check/abort.

## 4. Hỗ trợ status flags

`LCPStatus` expose các cờ theo status byte: Message Identifier, Synchronization, Busy, Request Aborted, No Request Active, Buffer Overrun, Not Supported và Message Type.

Client cung cấp hai thao tác message-level được mô tả ở trang 24:

- `check_delayed_request()` gửi payload `0x7D`.
- `abort_delayed_request()` gửi payload `0x7E`.

Không tự động poll hoặc retry delayed request. Firmware thật cần được xác minh trước khi đưa quy trình delayed command vào production.

## 5. Use Case liên quan

Phase 2 tạo nền tảng kỹ thuật cho UC-01, UC-02 và các thao tác truy vấn/điều khiển còn lại. Chưa tuyên bố các Use Case nghiệp vụ đã hoàn thành vì chưa tích hợp các service và API trong Phase này.

## 6. Kiểm thử thực tế

Lệnh đã chạy:

```bash
python -m compileall -q lcp tests
python -m pytest tests/unit -v
```

Kết quả lần chạy cuối:

```text
24 passed in 0.18s
```

Test chạy trên Python 3.13.5 và pytest 9.0.2 trong môi trường hiện tại. Không sử dụng thiết bị LCR.iQ vật lý.

## 7. Vấn đề còn tồn tại

1. Cần kiểm chứng byte-level với packet capture từ thiết bị thật.
2. Cần kiểm chứng status response và delayed-request behavior trên firmware đích.
3. Chưa có simulator; Phase 3 sẽ cung cấp kiểm thử client-server có state.
4. Chưa tích hợp LCPClient vào `lcp_reader.py` để tránh thay đổi đồng thời nhiều tầng trước khi simulator xác nhận.
5. Lock hiện tại chỉ bảo vệ một cặp request/response. Business operation lock cho chuỗi Set Preset + Start + verify sẽ được làm ở service layer.
6. `is_connected` cho biết socket object còn được giữ, không phải health-check bảo đảm thiết bị vẫn online.

## 8. Cách chạy

```bash
pip install -r requirements.txt
pytest tests/unit -v
```

Xem `docs/PHASE2_WALKTHROUGH.md` để học từng module trước khi chuyển sang Phase 3.
