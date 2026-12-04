# LCR.iQ Integration – Phase 4: Business Services

Phase 4 bổ sung ba business service trên LCP Client:

- `DeviceService`
- `DeliveryService`
- `TransactionService`

Các service dùng chung `DeviceOperationCoordinator` để tuần tự hóa thao tác ở cấp nghiệp vụ.

## 1. Cài đặt

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## 2. Chạy toàn bộ tests

```powershell
python -m compileall -q lcp simulator services tests
python -m pytest -v
```

Phase 4 được phát triển/test với Fake LCR.iQ trên localhost; không cần thiết bị thật để chạy test suite.

## 3. Ví dụ khởi tạo service

Mở terminal thứ nhất:

```powershell
python -m simulator --host 127.0.0.1 --port 10000
```

Terminal thứ hai:

```python
from lcp.client import LCPClient
from services import LCRIntegrationServices

client = LCPClient(
    host="127.0.0.1",
    port=10000,
    to_node=250,
    from_node=254,
)

services = LCRIntegrationServices(client)

try:
    services.connect()  # TCP connect + LCP synchronization

    identity = services.device.get_product_identity()
    print(identity)

    measurements = services.device.get_measurements()
    print(measurements)

    # Đơn vị nhập là volume hiển thị; service tự đọc Field 39.
    start_result = services.delivery.start_delivery("12.34", preset_field=5)
    print(start_result)

    pause_result = services.delivery.pause_delivery()
    print(pause_result)

    end_result = services.delivery.end_delivery()
    print(end_result)

    # Chỉ đọc transaction đầu hàng đợi; không tự xóa.
    transaction = services.transactions.get_oldest_transaction()
    print(transaction)

    # Xóa cần truyền sale number để xác nhận record mong muốn.
    if transaction is not None:
        result = services.transactions.acknowledge_oldest_transaction(
            transaction.sale_number
        )
        print(result)
finally:
    services.disconnect()
```

Có thể sử dụng context manager để đóng kết nối tự động:

```python
with LCRIntegrationServices(client) as services:
    print(services.device.get_product_identity())
```

## 4. Cấu trúc thư mục

```text
services/
├── __init__.py
├── _base.py
├── constants.py
├── exceptions.py
├── models.py
├── coordinator.py
├── integration.py
├── device_service.py
├── delivery_service.py
└── transaction_service.py
```

Nếu service trả `QUEUED` vì request vẫn BUSY sau các lần Check Request tự động, bạn có thể tiếp tục kiểm tra mà không phát lại command gốc:

```python
try:
    response = services.check_delayed_request()
    print(response.payload)
except Exception as exc:
    print(type(exc).__name__, exc)  # DeviceBusyError nếu thiết bị vẫn đang xử lý
```

Có thể gọi `services.abort_delayed_request()` khi nghiệp vụ cho phép hủy. Không hủy một thao tác thiết bị đang chạy nếu chưa xác nhận quy trình vận hành.

## 5. Trạng thái nghiệp vụ

| State | Ý nghĩa |
|---|---|
| `PRESET_SET` | Ghi preset đã được thiết bị xác nhận |
| `ACTIVE` | Đã đọc lại và xác nhận Delivery Active |
| `PAUSED` | Delivery Active vẫn bật nhưng Flow Active tắt / Stop Request bật |
| `COMPLETED` | Đã xác nhận Delivery Active tắt sau End |
| `QUEUED` | Thiết bị còn xử lý delayed request hoặc lệnh được queue |
| `REJECTED` | Business precondition hoặc Return Code từ chối |
| `UNKNOWN` | Command đã gửi nhưng chưa thể xác định kết quả |

Đây là application states, không phải enum trạng thái chính thức của LCR.iQ.

## 6. Lưu ý an toàn

- Không tự gửi lại Start/Stop/End/Delete khi kết quả là `UNKNOWN`.
- `get_oldest_transaction()` không xóa record.
- `acknowledge_oldest_transaction()` là thao tác destructive và yêu cầu sale number.
- Đọc ticket không tự clear Ticket Pending.
- Đừng dùng Fake LCR.iQ để suy ra timing/hành vi vật lý của pump, valve hoặc printer.

## 7. Tài liệu học

Đọc `docs/PHASE4_WALKTHROUGH.md` để hiểu từng service bằng tiếng Việt và so sánh với Java/Spring Boot.
