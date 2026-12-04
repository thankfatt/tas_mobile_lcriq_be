# Phase 8 – Hướng dẫn học và vận hành hai entry point

Tài liệu này dành cho người biết Java/Spring Boot nhưng mới tiếp cận Python. Mục tiêu là giúp bạn biết file nào để chạy ứng dụng, file nào để debug LCP và các module nào thực sự chứa logic.

## 1. Hai file ở root là gì?

### `lcp_reader.py` – Backend entry point

Đây là file bạn dùng để khởi chạy Backend:

```powershell
python lcp_reader.py
```

Nó không tự chứa toàn bộ REST API. File này gọi `api.cli.main()`; CLI đọc cấu hình rồi khởi chạy Uvicorn để phục vụ FastAPI application.

So sánh với Java:

- `lcp_reader.py` gần với `public static void main(String[] args)`.
- `api/cli.py` là phần bootstrap/launcher.
- `api/app.py` gần với nơi khai báo Spring Boot controllers và application lifecycle.
- `api/runtime.py` điều phối connection, monitoring và recovery.
- `services/` chứa business logic.
- `lcp/` là tầng giao tiếp giao thức và TCP.

### `lcp_console.py` – Diagnostic tool

Dùng để gửi payload LCP bằng tay, không đi qua HTTP API:

```powershell
python lcp_console.py --host 127.0.0.1 --port 10000
```

Luồng hoạt động:

1. Đọc `.env` và command-line arguments.
2. Tạo `LCPClient`.
3. Mở TCP socket.
4. Gửi LCP synchronization một lần cho session.
5. Nhận payload HEX từ người vận hành.
6. Gửi command qua `LCPClient.send_command()`.
7. Client tách frame, kiểm tra CRC, node address, response type và Message Identifier.
8. Console in metadata và payload HEX.

Console không tự đoán kiểu dữ liệu của mọi payload. Khi bạn nhập command `0x40`, cần biết field number và kiểu field theo tài liệu LCP để diễn giải các byte trả về.

## 2. Các khái niệm Python mới trong Console

| Python | Giải thích | Gần với Java |
|---|---|---|
| `argparse` | Đọc tham số dòng lệnh | `args4j`, `picocli` |
| `Sequence[str]` | Type hint cho danh sách argument | `List<String>` ở mức mô tả kiểu |
| `bytes` | Chuỗi byte bất biến | `byte[]` nhưng immutable |
| `try/except` | Bắt lỗi | `try/catch` |
| `finally` | Luôn chạy khi thoát block | `finally` |
| `with` | Context manager quản lý tài nguyên | Tương tự try-with-resources về mục đích |
| `dataclass` | Tự tạo constructor/so sánh/hiển thị cho object dữ liệu | Có nét giống record |

### `parse_hex_input()`

Function này nhận chuỗi do người dùng nhập và chuyển thành `bytes`.

Ví dụ:

```python
payload = parse_hex_input("40 00 04")
print(payload)       # b'@\\x00\\x04'
print(payload.hex()) # 400004
```

Không gửi chuỗi text trực tiếp qua TCP; LCP làm việc với byte. Vì vậy việc chuyển HEX thành bytes là cần thiết.

### `format_response()`

Function này chỉ trình bày một `LCPResponse` đã được client xác thực. Nó in địa chỉ node, status, sequence, payload và CRC. Nó không tự thay thế kiểm tra CRC; phần kiểm tra đã làm ở `lcp/` trước khi trả `LCPResponse`.

## 3. Các lệnh Console

| Lệnh | Tác dụng |
|---|---|
| `28` | Gửi payload Get Delivery Status |
| `23` | Gửi payload Get Machine Status |
| `40 00 04` | Get Extended Field Data field 4 |
| `check` | Gửi Message `0x7D` kiểm tra delayed request |
| `abort` | Gửi Message `0x7E` yêu cầu abort delayed request |
| `reconnect` | Đóng TCP cũ, tạo TCP mới và LCP sync lại |
| `q` | Thoát và đóng socket |

Lệnh `check`/`abort` không phải cơ chế gửi lại command ban đầu. Nếu command có kết quả UNKNOWN, không tự ý phát lại payload điều khiển. Hãy reconnect và đọc trạng thái thiết bị trước.

## 4. `api/cli.py` và `lcp_reader.py`

Có thể chạy theo hai cách:

```powershell
python lcp_reader.py
```

hoặc:

```powershell
python -m api
```

Hai cách gọi cùng một `main()` để tránh có hai cơ chế khởi động Backend khác nhau.

Ví dụ override cấu hình:

```powershell
python lcp_reader.py --host 127.0.0.1 --port 5000 --lcr-host 127.0.0.1 --lcr-port 10000
```

`--host` và `--port` là địa chỉ/cổng HTTP API. `--lcr-host` và `--lcr-port` là địa chỉ/cổng TCP của thiết bị hoặc Simulator. Đây là hai kết nối khác nhau:

- ReactJS → FastAPI: HTTP.
- FastAPI → LCR.iQ: TCP/LCP.

## 5. Vì sao default là localhost?

Mặc định `.env.example` đặt cả API và thiết bị ở localhost để bạn có thể học và test với Simulator. Đây là cấu hình ít rủi ro hơn so với tự động bind API ra mọi network interface hoặc kết nối ngay tới thiết bị thật.

Khi kết nối thiết bị vật lý, phải cập nhật `LCR_HOST` và xác nhận IP/port/node address trên mạng đang triển khai. Nếu frontend chạy trên một máy khác, cần đánh giá cấu hình API bind, CORS, firewall và authentication trước khi đổi `API_HOST=0.0.0.0`.

## 6. Đường đi của một request Start

```text
POST /api/delivery/start
        |
        v
api/app.py: start_delivery()
        |
        v
api/runtime.py: get_services()
        |
        v
services/delivery_service.py: start_delivery()
        |
        +--> đọc Delivery Status
        +--> kiểm tra ticket pending và lỗi cản Start
        +--> ghi preset nếu được yêu cầu
        +--> gửi Issue Command 0x24/0x00
        +--> đọc trạng thái để xác nhận
        |
        v
lcp/client.py: send_command()
        |
        v
TCP socket -> LCR.iQ
```

Nếu mất response sau khi đã gửi command, ứng dụng phải báo UNKNOWN. Không được tự gửi Start lần hai vì có thể thiết bị đã bắt đầu delivery.

## 7. Test nhanh local

Terminal 1:

```powershell
python -m simulator --host 127.0.0.1 --port 10000
```

Terminal 2:

```powershell
python lcp_reader.py
```

Mở Swagger: `http://127.0.0.1:5000/docs`.

Gọi `POST /api/connect`, sau đó `GET /api/status`. Để thử Console riêng, trước tiên gọi `POST /api/disconnect` để Backend nhả single TCP session, rồi chạy:

```powershell
python lcp_console.py --host 127.0.0.1 --port 10000
```

Fake Simulator ở chế độ MVP chỉ cho phép một master TCP session cùng lúc. Không chạy Console và Backend cùng chiếm kết nối Simulator đồng thời.

## 8. Những gì cần bạn kiểm tra trước khi dùng thiết bị thật

- IP thiết bị hiện tại có đúng `192.168.1.30` không?
- Port LCP có đúng `10000` không?
- Device node và host node có đúng cấu hình không?
- ReactJS gửi preset value theo đơn vị volume hiển thị hay raw integer?
- Frontend có đang dùng alias GET `/api/connect` và `/api/disconnect` không? Nên chuyển sang POST.
- Có Authentication/Authorization và firewall phù hợp chưa?
- Nhà sản xuất/đơn vị tích hợp đã xác minh hành vi vật lý khi mất điện và khi printer offline chưa?

Chỉ sau khi xác minh các điểm này mới lên kế hoạch nghiệm thu với thiết bị thật. Simulator không thể xác nhận hành vi bơm, van, relay hoặc printer vật lý.
