# Phase 5 – FastAPI HTTP Backend

> **Historical document:** this file describes the original Phase 5 rollout. Its Simulator, persistent monitoring, and reconnect examples are obsolete and must not be used for the current project. The current implementation uses request-scoped `DeviceRuntime.device_session()` and no simulator/background worker. See the root `README.md` and `docs/PHASE5_IMPLEMENTATION_REPORT.md` for current status.

## Phạm vi

Phase 5 thêm FastAPI HTTP layer và kết nối tới Business Services ở Phase 4. LCP Client và Simulator của Phase 2–3 được giữ lại. Hai file gốc vẫn nằm trong `legacy/` và chưa được chuyển đổi thành entry point cuối cùng.

## Cài đặt

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Chạy với Fake LCR.iQ

Terminal 1:

```powershell
python -m simulator --host 127.0.0.1 --port 10000
```

Terminal 2:

```powershell
# Hoặc sửa trực tiếp .env sau khi copy .env.example
python -m api
```

Swagger UI: `http://127.0.0.1:5000/docs`

## Endpoint

| Method | Endpoint | Chức năng |
|---|---|---|
| GET | `/health` | Health của API process |
| GET | `/api/status` | Connection, device, measurements, stale flag |
| GET | `/api/data` | Alias tương thích `/api/status` |
| GET | `/api/connection` | Connection state |
| POST | `/api/connect` | Kết nối và đồng bộ LCP |
| POST | `/api/disconnect` | Dừng monitor và đóng TCP |
| POST | `/api/monitor/refresh` | Đọc snapshot ngay |
| GET | `/api/device/identity` | Product ID và Product Name |
| GET | `/api/device/version` | Firmware version |
| GET | `/api/device/status` | Machine Status `0x23` |
| GET | `/api/device/measurements` | Flow, gross/net, temperature, delivery status |
| GET | `/api/delivery/status` | Delivery Status `0x28` |
| POST | `/api/delivery/preset` | Ghi preset field 5/6 |
| POST | `/api/delivery/start` | Start Delivery |
| POST | `/api/delivery/stop` | Pause/Stop Delivery |
| POST | `/api/delivery/end` | End Delivery |
| GET | `/api/transactions` | Đọc transaction cũ nhất; không xóa |
| POST | `/api/transactions/acknowledge` | Xác nhận và xóa đúng sale number |
| GET | `/api/transactions/last-delivery` | Chi tiết lần giao hàng cuối |
| GET | `/api/ticket` | Đọc ticket lines |

Các alias cũ được giữ: GET `/api/connect`, GET `/api/disconnect`, POST `/api/start`, POST `/api/stop`, POST `/api/end`. Frontend mới nên sử dụng POST connect/disconnect và `/api/delivery/*`.

## Ví dụ request

Start với preset:

```json
{
  "preset_value": "25.50",
  "preset_field": 5
}
```

Hoặc body cũ:

```json
{
  "preset_volume": "25.50",
  "preset_field": 5
}
```

Acknowledge transaction (destructive; bắt buộc confirm):

```json
{
  "expected_sale_number": 1001,
  "confirm": true
}
```

## Cấu hình

Sao chép `.env.example` thành `.env` (python-dotenv sẽ tự nạp file khi khởi chạy API). Các biến chính: `LCR_HOST`, `LCR_PORT`, `LCR_TO_NODE`, `LCR_FROM_NODE`, `API_HOST`, `API_PORT`, `CORS_ORIGINS`, `POLL_INTERVAL_SECONDS`, `STALE_AFTER_SECONDS` và `MONITORING_ENABLED`.

## Kiểm thử

```powershell
python -m pytest tests/api -v
python -m pytest -v
```

## Giới hạn

- GET transaction chỉ trả transaction cũ nhất theo semantics LCP `0x2A`.
- GET `/api/transactions?delete=true` bị từ chối; dùng POST acknowledge.
- Không có database lịch sử độc lập.
- Chưa có authentication/authorization.
- Automatic reconnect và recovery thuộc Phase 6.
- Chưa kiểm thử trên thiết bị LCR.iQ vật lý.
