# Phase 2 – LCP Protocol và TCP Client

## Mục tiêu

Phase này tách phần LCP protocol và TCP transport ra khỏi `lcp_reader.py`.
Chưa refactor business logic, HTTP API, polling hoặc delivery workflow.

## Cấu trúc

```text
lcr_iq_phase2/
├── lcp/
│   ├── __init__.py
│   ├── protocol.py
│   ├── stream_parser.py
│   ├── client.py
│   └── exceptions.py
├── tests/unit/
│   ├── test_protocol.py
│   └── test_client.py
└── requirements.txt
```

## Căn cứ protocol

- LCP frame format, status bits, địa chỉ, length: tài liệu Revision L, trang 3.
- ESC và CRC: trang 4.
- Ví dụ `LCPBuildMessage`, seed `0x7E7E`: trang 6.
- Ví dụ `LCPAppendByte`, đưa ESC vào CRC: trang 7.
- Thuật toán CRC: trang 8.
- Check Request `0x7D` và Abort Request `0x7E`: trang 24.

### CRC

Implementation khởi tạo CRC bằng `0x7E7E` theo code C mẫu. Phần header và data được escape trước khi tính CRC; byte ESC được chèn cũng được tính. Hai byte CRC không tham gia phép tính CRC, nhưng bản thân chúng vẫn được escape khi truyền.

### TCP stream framing

`LCPStreamParser` không dựa vào ranh giới của `recv()`. Parser dò `~~`, giải escape theo từng byte, đọc đủ 4 byte header để biết `len`, sau đó lấy đủ `len` byte data và 2 byte CRC. Parser giữ lại fragment chưa hoàn chỉnh qua những lần `feed()` tiếp theo.

### Delayed request

Response status bit 2 được thể hiện bằng `DeviceBusyError`. Client không tự gửi lại command. Hai API tường minh `check_delayed_request()` (message `0x7D`) và `abort_delayed_request()` (message `0x7E`) phản ánh phần tương thích ngược được mô tả ở trang 24. Việc dùng hai lệnh này trên firmware cụ thể vẫn cần xác minh.

## Cài đặt và chạy test

```bash
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
pytest tests/unit -v
```

## Ví dụ sử dụng

```python
from lcp.client import LCPClient

with LCPClient(
    host="192.168.1.30",
    port=10000,
    to_node=250,
    from_node=254,
) as client:
    client.synchronize()
    response = client.send_command(bytes([0x28]))
    print(response.payload.hex(" "))
```

Không gửi command thường trước khi gọi `synchronize()` trên mỗi TCP session.

## Những giới hạn còn lại

- Chưa chạy với thiết bị LCR.iQ vật lý.
- Chưa có Fake LCR.iQ server; sẽ triển khai trong Phase 3.
- Chưa thay thế trực tiếp `LCClient` trong `lcp_reader.py`; phần adapter/tích hợp sẽ được lên kế hoạch khi refactor business services.
- Khi timeout sau khi gửi, client trả `CommandOutcomeUnknownError`, đóng socket và không tự retry. Ứng dụng cần reconnect và đọc trạng thái thiết bị.
- Kiểm tra status flags dựa theo bảng status byte của tài liệu Revision L; cần kiểm chứng trên model/firmware đích.
