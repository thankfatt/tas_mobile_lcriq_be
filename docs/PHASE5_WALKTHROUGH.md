# Python Code Walkthrough – Phase 5: HTTP API

Tài liệu này dành cho người mới học Python có nền tảng Java/Spring Boot.
Mục tiêu là giúp bạn theo dõi một HTTP request từ ReactJS qua FastAPI xuống
Business Services rồi tới LCP Client.

## 1. Kiến trúc Phase 5

```text
ReactJS
   |
   | HTTP / JSON
   v
FastAPI (api/app.py)
   |
   v
DeviceRuntime (api/runtime.py)
   |
   v
LCRIntegrationServices
   |          |             |
 Device    Delivery     Transaction
 Service   Service       Service
   \          |             /
    \         |            /
     DeviceOperationCoordinator
                 |
                 v
             LCPClient
                 |
              TCP/LCP
                 |
                 v
              LCR.iQ
```

So sánh với Spring Boot:

| Python/FastAPI | Java/Spring Boot gần tương đương |
|---|---|
| `api/app.py` và `create_app()` | Application configuration / Spring Boot application |
| `@router.get`, `@router.post` | `@GetMapping`, `@PostMapping` |
| Pydantic request model | DTO + Bean Validation |
| `DeviceRuntime` | Singleton bean quản lý lifecycle và shared state |
| Business Services | `@Service` |
| Exception handler | `@ControllerAdvice` / `@ExceptionHandler` |
| `ApiSettings.from_env()` | `@ConfigurationProperties` gần tương đương |
| `TestClient` | MockMvc / WebTestClient ở cấp HTTP integration |

## 2. Những file cần học trước

1. `api/schemas.py`: Request DTO và validation.
2. `api/app.py`: HTTP routes và exception mapping.
3. `api/runtime.py`: vòng đời kết nối, snapshot, monitoring thread.
4. `api/config.py`: cấu hình thông qua environment variables.
5. `api/serialization.py`: chuyển dataclass/Decimal/bytes sang JSON.

## 3. Request đi qua hệ thống như thế nào?

Ví dụ `POST /api/delivery/start`:

1. Frontend gửi JSON như `{"preset_value":"25.50","preset_field":5}`.
2. FastAPI nhận request và parse JSON.
3. `StartDeliveryRequest` trong `schemas.py` kiểm tra kiểu dữ liệu, giá trị volume và field preset.
4. Route `start_delivery()` lấy `DeviceRuntime` đã được tạo một lần cho app.
5. `runtime.get_services()` kiểm tra đã có kết nối thiết bị hay chưa.
6. Route gọi `services.delivery.start_delivery(...)`.
7. `DeliveryService` kiểm tra trạng thái, có thể ghi preset và gửi Issue Command.
8. `LCPClient` đóng gói frame, gửi TCP và kiểm tra response.
9. Business service trả `DeliveryCommandResult`.
10. `to_primitive()` chuyển dataclass và Decimal thành dữ liệu JSON.
11. FastAPI trả response về ReactJS.

## 4. Cách hiểu decorator route

```python
@router.post("/api/delivery/start")
def start_delivery(payload: StartDeliveryRequest):
    ...
```

`@router.post(...)` là decorator. Nó đăng ký function `start_delivery` làm handler cho HTTP POST path tương ứng.

Trong Spring Boot, ý tưởng gần với:

```java
@PostMapping("/api/delivery/start")
public DeliveryResult start(@Valid @RequestBody StartRequest payload) {
    ...
}
```

Decorator của Python là cú pháp gọi function để bọc/đăng ký function; nó không hoàn toàn giống Java annotation.

## 5. Pydantic và validation

`api/schemas.py` định nghĩa dữ liệu client được phép gửi.

- `Decimal`: phù hợp giá trị volume cần giữ chính xác hơn float.
- `Field(gt=0)`: giá trị phải lớn hơn 0.
- `model_validator`: kiểm tra quan hệ giữa nhiều field.
- `extra="forbid"`: không chấp nhận field ngoài contract.

Request Start chấp nhận cả `preset_value` (tên mới) và `preset_volume` (tên cũ để tương thích), nhưng không cho gửi cả hai đồng thời.

## 6. DeviceRuntime và monitoring

`DeviceRuntime` giữ đúng một `LCRIntegrationServices` cho app process.

- `connect()`: tạo LCPClient, mở TCP, đồng bộ LCP, đọc identity/version và snapshot ban đầu.
- `refresh_snapshot()`: đọc measurement và cập nhật timestamp.
- `_monitor_loop()`: worker nền đọc snapshot theo chu kỳ khi monitoring được bật.
- `disconnect()`: dừng worker rồi đóng socket.
- `get_status()`: trả bản sao trạng thái và tính `stale` dựa trên `last_updated`.

Phase 5 chỉ đánh dấu ERROR khi đọc thiết bị thất bại. Tự động reconnect và state reconciliation thuộc Phase 6.

## 7. API lỗi và HTTP status

| HTTP | Ý nghĩa |
|---|---|
| 200 | Request được xử lý; xem thêm `success/state` vì command có thể bị REJECTED/UNKNOWN |
| 400 | Thiếu xác nhận destructive action |
| 405 | Client thử xóa transaction bằng GET |
| 409 | BUSY, trạng thái không phù hợp, transaction thay đổi hoặc command outcome UNKNOWN |
| 422 | Request validation hoặc device command bị từ chối |
| 502 | Response thiết bị không đúng cấu trúc business |
| 503 | Thiết bị chưa kết nối / TCP không khả dụng |
| 504 | Timeout kết nối/đọc response |

Lưu ý: `HTTP 200` không có nghĩa delivery đã thành công. Frontend phải kiểm tra `success` và `state` trong body. Ví dụ `UNKNOWN` không được tự động gửi lại command.

## 8. Transaction safety

`GET /api/transactions` chỉ đọc transaction cũ nhất. Giao thức Message `0x2A` không có index; đọc lặp không tự chuyển sang transaction kế tiếp.

Không hỗ trợ xóa qua `GET ?delete=true`. Xóa phải dùng:

```json
{
  "expected_sale_number": 1001,
  "confirm": true
}
```

Gửi tới `POST /api/transactions/acknowledge`. Backend đọc lại sale number trước khi xóa để tránh xóa nhầm record nếu hàng đợi đã thay đổi.

## 9. Chạy local

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Chạy simulator ở terminal thứ nhất:

```powershell
python -m simulator --host 127.0.0.1 --port 10000
```

Sao chép `.env.example` thành `.env`, sau đó sửa `LCR_HOST=127.0.0.1` nếu đang chạy simulator cùng máy. `python-dotenv` sẽ tự nạp file này.

Chạy API ở terminal thứ hai:

```powershell
python -m api
```

Mở Swagger UI tại `http://127.0.0.1:5000/docs`.

## 10. Chạy test

```powershell
python -m pytest tests/api -v
python -m pytest -v
```

Test API dùng FastAPI TestClient và Fake LCR.iQ TCP Server. Không cần thiết bị thật.

## 11. Bảo mật và giới hạn

- CORS chỉ giới hạn browser origins; CORS không phải authentication.
- Phase 5 chưa thêm Authentication/Authorization vì cần thống nhất với ReactJS/deployment.
- Không đưa API bind `0.0.0.0` ra Internet khi chưa có reverse proxy, TLS, authentication và network controls.
- GET `/api/connect` và GET `/api/disconnect` chỉ giữ lại làm alias tương thích cũ. Frontend mới phải dùng POST.
- Auto reconnect và recovery chưa được triển khai ở phase này.
- API không tạo transaction history riêng trong database; việc đọc transaction bị giới hạn bởi semantics LCP hiện tại.
