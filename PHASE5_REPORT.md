# Báo cáo Phase 5 – HTTP API

> **Tài liệu lịch sử:** các hướng dẫn Simulator, monitoring worker và port trong nội dung dưới đây phản ánh phiên bản cũ. Không dùng chúng cho kiến trúc hiện tại. FastAPI, cấu hình, các route hiện có và session-per-request runtime đã được duy trì/cập nhật ở Phase 8.x; xem `docs/PHASE5_IMPLEMENTATION_REPORT.md`.

## Kết quả

Phase 5 đã thêm một lớp REST API bằng FastAPI và kết nối tới các Business Services Phase 4 thông qua một `DeviceRuntime` dùng chung.

### File mới

- `api/__init__.py`: package API.
- `api/app.py`: FastAPI application, routes, CORS và exception handlers.
- `api/config.py`: cấu hình từ environment variables.
- `api/runtime.py`: lifecycle kết nối, trạng thái và monitoring worker.
- `api/schemas.py`: Pydantic request models.
- `api/serialization.py`: chuyển dataclass/Decimal/bytes thành JSON-friendly values.
- `api/__main__.py`: lệnh `python -m api`.
- `tests/api/*`: API tests qua FastAPI TestClient và Fake LCR.iQ.
- `.env.example`: mẫu cấu hình; `python-dotenv` tự nạp `.env` khi khởi chạy.
- `docs/PHASE5_WALKTHROUGH.md`: hướng dẫn đọc code bằng tiếng Việt.

### File cập nhật

- `requirements.txt`: thêm FastAPI, Uvicorn, HTTPX và python-dotenv.
- `README.md`, `README_PHASE5.md`: hướng dẫn chạy và API reference.

Không sửa protocol, TCP client, business services hoặc hai file gốc trong `legacy/` ở Phase 5.

## Endpoint được triển khai

| Method | Endpoint | Ghi chú |
|---|---|---|
| GET | `/health` | Health của API process, không khẳng định thiết bị đang connected |
| GET | `/api/status`, `/api/data` | Trạng thái, device info, measurements, stale |
| GET | `/api/connection` | Connection state |
| POST | `/api/connect` | TCP connect + LCP sync + snapshot ban đầu |
| POST | `/api/disconnect` | Dừng monitor + đóng socket |
| POST | `/api/monitor/refresh` | Đọc snapshot tức thời |
| GET | `/api/device/identity` | Message `0x00` |
| GET | `/api/device/version` | Message `0x26` |
| GET | `/api/device/status` | Message `0x23` |
| GET | `/api/device/measurements` | Fields đo và Delivery Status |
| GET | `/api/delivery/status` | Message `0x28` |
| POST | `/api/delivery/preset` | Set Field `0x21` |
| POST | `/api/delivery/start` | Start Delivery |
| POST | `/api/delivery/stop` | Pause/Stop |
| POST | `/api/delivery/end` | End Delivery |
| GET | `/api/transactions` | Chỉ đọc transaction cũ nhất |
| POST | `/api/transactions/acknowledge` | Confirm + sale number trước khi delete |
| GET | `/api/transactions/last-delivery` | Last Delivery Details |
| GET | `/api/ticket` | Ticket lines |

Alias tương thích cũ: GET `/api/connect`, GET `/api/disconnect`, POST `/api/start`, POST `/api/stop`, POST `/api/end`, GET `/api/data`.

## Quyết định contract và safety

1. Giữ endpoint cũ quan trọng để giảm thay đổi phía ReactJS.
2. GET connect/disconnect chỉ là alias legacy; endpoint chuẩn là POST.
3. GET `/api/transactions` tuyệt đối không xóa transaction.
4. `GET /api/transactions?delete=true` trả 405; destructive operation dùng POST acknowledge với `confirm=true` và `expected_sale_number`.
5. Decimal volume được serialize thành string để giữ độ chính xác.
6. Error responses có mã machine-readable.
7. `UNKNOWN` là trạng thái hợp lệ của command và frontend không được tự retry.
8. Monitoring worker chỉ đọc; nó dùng chung coordinator để không xen giữa business operation.
9. `stale` được tính từ `last_updated` và cấu hình `STALE_AFTER_SECONDS`.
10. Phase 5 phát hiện lỗi kết nối và đặt state ERROR; automatic reconnect/reconciliation để Phase 6.

## Kiểm thử

- API tests: 19 passed.
- Toàn bộ suite: 88 passed.
- Environment: Python 3.13.5, pytest 9.0.2, FastAPI 0.128.2, HTTPX 0.28.1 trên Linux.
- OpenAPI schema: 19 paths / 19 operations.
- Test API sử dụng FastAPI TestClient và Fake LCR.iQ TCP Server.
- Full-suite command xác nhận kết quả: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q` → 88 passed trong 33.34 giây.
- API test command: `python -m pytest tests/api -q` → 19 passed trong 9.49 giây.
- `python -m compileall -q api lcp services simulator tests`: PASS.
- Chưa có test trên Windows và thiết bị thật.

## Các giới hạn chưa hoàn thành

- Không có Authentication/Authorization.
- CORS không phải cơ chế xác thực.
- Không có database lưu transaction history riêng.
- LCP Message `0x2A` chỉ trả transaction cũ nhất; API không giả vờ trả toàn bộ history.
- Chưa có automatic reconnect, retry/backoff và recovery workflow.
- Chưa cập nhật `lcp_console.py` và `lcp_reader.py` gốc; hai file còn nằm trong `legacy/`.
- Chưa xác minh contract với ReactJS source thực tế vì frontend source chưa được cung cấp trong Phase này.
- Chưa kết nối LCR.iQ vật lý.

## Cách chạy

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Terminal 1:

```powershell
python -m simulator --host 127.0.0.1 --port 10000
```

Terminal 2:

```powershell
$env:LCR_HOST="127.0.0.1"
$env:LCR_PORT="10000"
$env:API_HOST="127.0.0.1"
$env:API_PORT="5000"
python -m api
```

Swagger: `http://127.0.0.1:5000/docs`

Test:

```powershell
python -m pytest tests/api -v
python -m pytest -v
```
