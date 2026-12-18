# LCR.iQ Integration System

Project Python tích hợp Java Backend và Flutter với thiết bị LCR.iQ qua TCP/IP + LCP. FastAPI là lớp HTTP duy nhất giao tiếp với thiết bị. Automated tests dùng mock; real-device test không chạy tự động.

## 1. Kiến trúc

```text
HTTP Client / Swagger
        |
        v
Controllers (controllers/)  -- Authentication/JWT (security/)
        |
        v
Services (services/)  ----------------------> DeviceRuntime / LCP services
        |                                                  |
        v                                                  v
Repositories (repositories/)                       LCPClient (lcp/)
        |                                                  |
        v                                                  v
Entities (entities/) -> SQLAlchemy -> MySQL         TCP / LCP -> LCR.iQ

`api/app.py` composes the FastAPI app and preserves the existing device routes. `api/`, `routers/` and `models/` retain compatibility imports during the transition.
```

## 2. Cấu trúc thư mục

- `lcp/`: LCP frame, CRC, escaping, stream parser, TCP client và exceptions.
- `services/`: Device, Delivery, Transaction/Ticket services và operation coordinator.
- `alembic/`: versioned database migrations.
- `controllers/`: HTTP controllers for authentication, master-data CRUD and measurement sessions.
- `services/`: business rules for database CRUD/session workflows and existing LCP operations.
- `repositories/`: SQLAlchemy persistence queries used by services.
- `entities/`: SQLAlchemy entities mapped to the seven database tables.
- `schemas/`: HTTP request models.
- `security/`: JWT signing/validation and role dependencies.
- `config/` và `database/`: application settings, engine and request-scoped database sessions.
- `api/`: FastAPI application composition, existing device endpoints, JWT dependencies and request-scoped device runtime.
- `routers/` và `models/`: compatibility imports; new code should use `controllers/` and `entities/`.
- `tests/unit/`: kiểm thử logic cô lập bằng mock/fake objects, không mở TCP.
- `tests/real_device/`: kiểm thử thiết bị thật, chỉ chạy khi bật flag rõ ràng.
- `docs/`: Walkthrough tiếng Việt cho từng Phase.
- `legacy/`: Hai file source gốc do dự án cung cấp, được lưu nguyên trạng để đối chiếu.
- `lcp_console.py`: Console diagnostic entry point mới.
- `lcp_reader.py`: Backend HTTP API entry point mới.

## 3. Yêu cầu môi trường

- Python 3.10 trở lên; bộ test Phase 8 đã chạy trên Python 3.13.5.
- Windows 10/11, Linux hoặc macOS.
- Thiết bị thật cần thiết cho kiểm chứng giao tiếp LCP đầu-cuối.

## 4. Cài đặt (Windows PowerShell)

Mở PowerShell tại thư mục project:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Nếu PowerShell chặn activate script, có thể dùng:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m api
```

## 5. Chạy Backend bằng file entry point cuối cùng

Terminal 2:

```powershell
python lcp_reader.py
```

Có thể chỉ định host/port trực tiếp:

```powershell
python lcp_reader.py --host 127.0.0.1 --port 5001 --lcr-host 127.0.0.1 --lcr-port 10000 --to-node 250 --from-node 254
```

Lệnh tương đương:

```powershell
python -m api
```

Swagger UI: `http://127.0.0.1:5001/docs`
OpenAPI JSON: `http://127.0.0.1:5001/openapi.json`

Health check: `http://127.0.0.1:5001/health`

Backend mặc định chỉ bind `127.0.0.1` để tránh vô tình mở API điều khiển thiết bị ra mạng. Nếu cần truy cập từ máy khác, phải thiết kế địa chỉ truy cập và Authentication/Authorization riêng. Không expose API hiện tại ra Internet hoặc mạng không tin cậy.

Mỗi request cần dữ liệu thiết bị sẽ tự mở một session TCP/LCP, đọc dữ liệu rồi đóng session. Không có auto polling, monitoring worker hoặc reconnect worker. Dashboard dùng `GET /api/v1/dashboard` khi người dùng bấm Refresh. Khóa điều phối là process-local; chạy một Uvicorn worker cho mỗi thiết bị.

## 6. Chạy Console bằng file entry point cuối cùng

Console là công cụ chẩn đoán LCP độc lập, không phải một phần của luồng ReactJS → API → Business Services.

```powershell
python lcp_console.py
```

Hoặc:

```powershell
python lcp_console.py --host 127.0.0.1 --port 10000 --to-node 250 --from-node 254
```

Sau khi TCP connect và LCP synchronization thành công, nhập payload HEX, ví dụ:

- `28`: Get Delivery Status.
- `23`: Get Machine Status.
- `00`: Get Product ID (gửi dưới dạng command sau khi đã sync).
- `40 00 04`: Get Extended Field Data, field 4.

Các lệnh tương tác:

- `check`: Message `0x7D`, kiểm tra delayed request.
- `abort`: Message `0x7E`, yêu cầu abort delayed request.
- `reconnect`: tạo TCP/LCP session mới.
- `help`: hiện hướng dẫn.
- `q`: thoát.

**Cảnh báo:** Console cho phép gửi payload tùy ý. Không gửi command điều khiển hoặc ghi field nếu chưa hiểu tác động và chưa được phép thao tác thiết bị. Khi command báo kết quả UNKNOWN, không gửi lại; hãy kết nối lại và đọc trạng thái thiết bị.

## 7. Cấu hình kết nối thiết bị thật

```env
LCR_HOST=127.0.0.1
LCR_PORT=10000
LCR_TO_NODE=250
LCR_FROM_NODE=254
```

Để chạy API trên máy phát triển với cấu hình thiết bị thật hiện hành, truyền các giá trị tập trung qua CLI:

```powershell
.\.venv\Scripts\python.exe -m api --host 127.0.0.1 --port 5001 --lcr-host 192.168.1.100 --lcr-port 10000 --to-node 250 --from-node 254
```

CLI đưa các tham số vào `ApiSettings`; runtime truyền chúng trực tiếp cho `LCPClient`. API chỉ bind `127.0.0.1`. Dùng port `10000` cho LCR.iQ thật theo cấu hình hiện hành; không tự đổi IP, port hay node address.

## 8. REST API cốt lõi

Phase 9 database configuration is read from `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_POOL_RECYCLE` and `DB_ECHO`. The SQLAlchemy engine is created once per process without opening a MySQL connection during module import. Set local credentials in `.env`; never commit a populated `.env`.

Check live DB connectivity in Swagger at `GET /api/v1/health/db`. It runs `SELECT 1`; success reports `database: connected`, while failure returns HTTP 503. The API console also logs the detailed exception for troubleshooting.

### JWT login and roles

The Swagger page includes a **Authorize** button and groups endpoints by function. The public login endpoint is `POST /api/v1/auth/token` with JSON `{"username":"...","password":"..."}`. Copy `access_token`, select **Authorize**, and paste the token (without adding another `Bearer` prefix). `GET /api/v1/auth/me` shows the signed-in account and role. Tokens expire after `JWT_ACCESS_TOKEN_MINUTES` (default 60).

Create or promote the first administrator after migrating the database:

```powershell
.\.venv\Scripts\python.exe -m scripts.create_admin --username admin
```

The command prompts for the password twice, requires at least 10 characters, and stores only a salted PBKDF2 hash. ADMIN can manage users and master records and use delivery control commands. OPERATOR can read driver/vehicle/device records and use measurement sessions assigned to their own account; they cannot manage master records or send delivery control commands. `/health` and the Swagger UI are public; API routes require a Bearer JWT except the login endpoint.

Set a private `JWT_SECRET_KEY` in `.env` for persistent token validation across server restarts. If it is absent or still has the example placeholder, the server generates a temporary random key when it starts, so existing tokens expire when the process restarts.

Run the initial schema migration and inspect the current revision with:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\alembic.exe revision --autogenerate -m "description"
```

Users, drivers, vehicles, devices and measurement sessions are available under `/api/v1`. Master records use list/create/get/patch/status endpoints; list routes support `skip`, `limit` and `is_active` and return newest records first (`id` descending). `PATCH /{id}` accepts only the documented fields of that record (unknown keys → 422) with the same range checks as create; `PATCH /{id}/status` requires a JSON boolean `{"is_active": true|false}`. An ADMIN cannot deactivate or demote their own account or the last active ADMIN (409). User creation accepts a password and stores only a PBKDF2-SHA256 hash. Device records are inventory metadata; the active LCP runtime continues to use the existing `LCR_*` settings.

A measurement session has one capture attempt. Capture atomically claims `NOT_CAPTURED → CAPTURING`, commits before reading the device, closes the request-scoped LCP session before snapshot persistence, then ends in `CAPTURED` or final `FAILED`. A unique `measurement_snapshots.session_id` constraint enforces at most one snapshot. Retry after failure returns HTTP 409. Complete requires `CAPTURED` and its snapshot. Read it at `GET /api/v1/measurements/sessions/{id}/snapshot`; there is no snapshot-list endpoint. Sessions store optional TAS plan fields `preset`, `target_quantity`, and `target_quantity_unit`; they are set on `POST /api/v1/measurements/sessions` or updated with `PATCH /api/v1/measurements/sessions/{id}` while the session is `IN_PROGRESS` and `NOT_CAPTURED`. These fields are TAS-only and do not send LCP control commands. Apply the schema update with `alembic upgrade head`.

| Method | Endpoint | Mục đích |
|---|---|---|
| GET | `/health` | Health check API |
| GET | `/api/status` | Snapshot và connection state |
| GET | `/api/connection` | Trạng thái kết nối |
| GET | `/api/v1/dashboard` | Dashboard showcase: device, status, measurements, delivery, meta |
| POST | `/api/connect` | Alias tương thích: đọc snapshot một lần rồi đóng session |
| POST | `/api/disconnect` | Alias tương thích; không có session nền để giữ |
| POST | `/api/monitor/refresh` | Manual refresh: mở session, đọc snapshot, đóng session |
| GET | `/api/device/identity` | Product ID và product name |
| GET | `/api/device/version` | Firmware version |
| GET | `/api/device/measurements` | Measurement fields |
| GET | `/api/device/field-parameters` | Discover LCR.iQ field type/width/security metadata via read-only `0x7A` (firmware support required) |
| POST | `/api/delivery/preset` | Set preset |
| POST | `/api/delivery/start` | Start delivery |
| POST | `/api/delivery/stop` | Pause/Stop delivery |
| POST | `/api/delivery/end` | End delivery |

Các alias tương thích từ source cũ được giữ: `GET /api/data`, `GET /api/connect`, `GET /api/disconnect`, `POST /api/start`, `POST /api/stop`, `POST /api/end`. GET connect/disconnect chỉ giữ để hỗ trợ frontend cũ; code frontend mới nên dùng POST.

Ví dụ Start:

```json
{
  "preset_value": "12.50",
  "preset_field": 5
}
```

Hoặc body cũ dùng `preset_volume`:

```json
{
  "preset_volume": "12.50",
  "preset_field": 5
}
```

Các API điều khiển mở session riêng nhưng không được gọi trên thiết bị thật trong giai đoạn kiểm thử chỉ đọc. Preset value được scale theo Field 39; nếu giá trị có nhiều chữ số thập phân hơn Field 39 cho phép hoặc vượt phạm vi signed 32-bit, API trả 422 `INVALID_PRESET_VALUE` và không gửi lệnh ghi nào. Cần xác nhận đơn vị payload với frontend trước khi vận hành.

Lỗi HTTP do API tự từ chối có `error.code` theo status: `BAD_REQUEST` (400), `UNAUTHORIZED` (401), `FORBIDDEN` (403), `NOT_FOUND` (404), `CONFLICT` (409), `VALIDATION_ERROR` (422), `BAD_GATEWAY` (502), `SERVICE_UNAVAILABLE` (503); status khác dùng `REQUEST_REJECTED`. Mã lỗi thiết bị (`DEVICE_TIMEOUT`, `DEVICE_BUSY`, …) giữ nguyên.

Transaction/ticket APIs and standalone security/machine status endpoints have been removed from the public API. Delivery APIs, measurement sessions, CRUD, and the measurement read APIs remain available.

### Demo: điều độ đăng ký trước, nhân viên giàn xuất hàng

Luồng dùng một thiết bị (cấu hình `LCR_*`) và tài khoản theo 3 role:

1. `alembic upgrade head` (migration `20261217_0003` thêm role `DISPATCHER`, trạng thái `REGISTERED`, cột `registered_by`, `delivery_step`).
2. ADMIN tạo tài khoản qua `POST /api/v1/users` với `role` = `DISPATCHER` (điều độ) hoặc `OPERATOR` (nhân viên giàn), cùng tài xế, xe và đúng một thiết bị đang hoạt động.
3. DISPATCHER đăng nhập frontend, đăng ký chuyến (tài xế, xe, lượng cần lấy) → `POST /api/v1/measurements/registrations`, phiên ở trạng thái `REGISTERED`.
4. OPERATOR thấy danh sách "Đăng ký chờ nhận xe", bấm **Nhận xe** (`/sessions/{id}/accept`, chỉ một người nhận được), rồi lần lượt **Nạp preset** (ghi lượng đăng ký vào Gross Preset, Field 5) → **Start** → **End** → **Chốt số** → **Hoàn tất**. Server chặn mọi bước sai thứ tự (409); lệnh thiết bị trả UNKNOWN không bao giờ được gửi lại tự động.
   - **Đồng bộ với thiết bị thật:** Start/End được xác minh tối đa khoảng 10 giây. Nếu chưa xác nhận kịp, server đọc trạng thái xuất (0x28, chỉ đọc) rồi cập nhật bước theo thiết bị. **End** bấm được cả khi web còn ở "Đã nạp preset": server đọc thiết bị trước và chỉ gửi End khi thiết bị đang mở lần xuất (nếu không thì trả 409). Nút **Đồng bộ thiết bị** (`POST /sessions/{id}/sync`) không gửi lệnh nào, chỉ đưa bước trên web về khớp với thiết bị (kể cả khi Start/End được bấm ngay trên thiết bị).

DISPATCHER không đọc được dữ liệu thiết bị và không gửi được lệnh điều khiển; chỉ xem và hủy (khi chưa nhận xe) các chuyến của mình.

## 9. Integration guides

- [API endpoint inventory](docs/API_INVENTORY.md)
- [API contract](API_CONTRACT.md)
- [Java Backend integration](docs/JAVA_BACKEND_INTEGRATION.md)
- [Flutter integration](docs/FLUTTER_INTEGRATION.md)
- [Readiness report](docs/API_READINESS_REPORT.md)

## 10. Chạy automated tests

Cài dependencies phát triển:

```powershell
python -m pip install -r requirements-dev.txt
```

Run the existing unit/full suite:

```powershell
python -m pytest tests/unit -q
python -m pytest -q
python -m compileall -q api services lcp tests
```

Hoặc chạy runner:

```powershell
.\scripts\run_tests.ps1
```

Linux/macOS:

```bash
bash scripts/run_tests.sh
```

## 11. Kết quả kiểm thử và readiness

| Kiểm tra | Kết quả |
|---|---|
| Compile source/tests | PASS |
| Unit + API + System (FakeLCR) | 84 PASS |
| Integration (FakeLCR) | 44 PASS |
| Compile source/tests | PASS |
| Hardware endpoints | NOT DEVICE VERIFIED in this integration-readiness task |

Historical test/hardware results in older phase documents apply to those runs only. Record fresh results in `docs/API_READINESS_REPORT.md` and do not infer device success from unit tests.

## 12. Tài liệu hiện hành

- `API_CONTRACT.md` và `API_RESPONSE_STANDARD.md` – API contract và response.
- `docs/API_INVENTORY.md` – danh sách route LCP đang được giữ.
- `docs/JAVA_BACKEND_INTEGRATION.md` và `docs/FLUTTER_INTEGRATION.md` – tích hợp client.
- `docs/SCREEN_FIELD_MAPPING.md` và các file mapping còn lại – tham chiếu field/device còn dùng.

## 13. Giới hạn và xác minh trước production

- Kết nối TCP tới `192.168.1.100:10000` chưa thành công từ môi trường Codex; xem `REAL_DEVICE_TEST_REPORT.md`.
- Chưa xác minh firmware/field behavior và timing trên đúng thiết bị triển khai.
- Chưa nghiệm thu printer, van, bơm, relay hoặc hành vi vật lý khi mất điện.
- Đã có JWT + phân quyền ADMIN/OPERATOR, nhưng chưa có HTTPS, đổi mật khẩu hay thu hồi token; vẫn không expose API ra mạng không tin cậy.
- Cần frontend source để nghiệm thu trực tiếp toàn bộ request/response contract và đơn vị preset.
- Không tự động retry command có kết quả UNKNOWN; người vận hành cần đọc lại trạng thái trước khi quyết định.

## 14. React frontend

Frontend được tách trong thư mục `frontend/`, dùng React + Vite và gọi backend qua HTTP API. Chạy backend ở terminal thứ nhất, sau đó chạy giao diện ở terminal thứ hai:

```powershell
cd frontend
npm install
npm run dev
```

Mở `http://localhost:5173`. Frontend mặc định gọi backend tại `http://127.0.0.1:5001` (cùng cổng mặc định của API); có thể đổi địa chỉ trong `frontend/.env.local` theo mẫu `frontend/.env.example`. Đăng nhập bằng tài khoản backend. Sau đăng nhập, frontend gửi JWT và tải `GET /api/v1/dashboard`; nút **Cập nhật** đọc lại dashboard theo yêu cầu.
