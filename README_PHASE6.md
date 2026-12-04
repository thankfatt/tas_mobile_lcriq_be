# Phase 6 – Recovery & Fault Tolerance

## Phạm vi hoàn thành

Phase 6 mở rộng `DeviceRuntime` ở Phase 5 với:

- Automatic reconnect có thể cấu hình.
- Exponential backoff và maximum retry delay.
- Giới hạn số lần retry tùy chọn (`0` = vô hạn).
- Health probe `Get Delivery Status (0x28)` khi monitoring tắt nhưng reconnect bật.
- Snapshot cũ được giữ lại và đánh dấu `stale` khi thiết bị offline.
- LCP synchronization lại trên mỗi TCP session mới.
- State reconciliation sau device reconnect và application restart.
- Đọc Device Identity, Version, Machine Status nếu hỗ trợ, Measurements và Delivery Status/Code.
- Đọc transaction cũ nhất khi bit `transaction_saved` bật, không delete.
- Ticket Pending được xác định qua Delivery Code; không in/clear tự động.
- Unknown command được đánh dấu cần reconciliation; không retry command gốc.
- Reconnect chờ `DeviceOperationCoordinator` nhả khóa trước khi đóng session cũ.
- Disconnect thủ công hủy worker và ngừng retry.

## Cài đặt

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

## Chạy với Fake LCR.iQ

Terminal 1:

```powershell
python -m simulator --host 127.0.0.1 --port 10000
```

Terminal 2:

```powershell
python -m api
```

Swagger UI: `http://127.0.0.1:5000/docs`

## Cấu hình reconnect

Trong `.env`:

```env
RECONNECT_ENABLED=true
RECONNECT_INITIAL_DELAY_SECONDS=1.0
RECONNECT_MAX_DELAY_SECONDS=30.0
RECONNECT_BACKOFF_MULTIPLIER=2.0
RECONNECT_MAX_ATTEMPTS=0
AUTO_CONNECT_ON_STARTUP=false
```

- `RECONNECT_MAX_ATTEMPTS=0`: retry vô hạn.
- `AUTO_CONNECT_ON_STARTUP=true`: API thử kết nối khi process khởi động. Nếu thiết bị chưa sẵn sàng, API vẫn chạy và worker thử lại khi lỗi thuộc nhóm transport.
- `POST /api/disconnect`: dừng reconnect tự động.
- `POST /api/connect`: yêu cầu kết nối thủ công và bắt đầu worker mới.

## API state mới

`GET /api/status` có thêm `desired_connected`, `reconnect_attempts`, `next_retry_in_seconds`, `last_recovery_at`, `recovery_required`, `command_outcome_unknown`, `recovery` và `recovery_generation`.

`connection_state` có thể là `DISCONNECTED`, `CONNECTING`, `CONNECTED`, `RECONNECTING` hoặc `ERROR`.

## Test

Chạy mỗi nhóm trong một lệnh riêng:

```powershell
python -m pytest tests/unit -v
python -m pytest tests/integration -v
python -m pytest tests/api -v
```

Phase 6 bổ sung test về restart thiết bị/ứng dụng, transaction/ticket status, power failure status bit, retry cap, cancel retry và operation lock.

## Quy tắc an toàn

- Không tự động gửi lại Start/Stop/End/Delete sau outcome UNKNOWN.
- Không tự động Start hoặc Resume sau reconnect.
- Không tự động xóa transaction.
- Không giả định delivery đã dừng chỉ vì TCP bị mất.
- Không xem snapshot cũ là live data khi offline.
- Recovery chỉ đọc và đối chiếu trạng thái. Hành vi vật lý khi mất điện phải được nhà sản xuất/đơn vị vận hành xác nhận.

## Giới hạn

- Chưa kiểm thử với thiết bị LCR.iQ vật lý.
- Không thể đảm bảo an toàn phần cứng chỉ bằng backend software.
- Ticket Pending được đọc qua Delivery Code; không thực hiện print/clear.
- Machine Status `0x23` có thể không được một số firmware hỗ trợ; runtime vẫn dùng Delivery Status `0x28` khi đó.
- Hai file gốc `lcp_console.py` và `lcp_reader.py` vẫn nằm trong `legacy/`; tích hợp entry point cuối cùng thuộc Phase 8.

## Hướng dẫn học

Đọc `docs/PHASE6_WALKTHROUGH.md` trước. Bắt đầu với `api/config.py`, sau đó học `DeviceRuntime` trong `api/runtime.py` và các test mới ở `tests/api/test_recovery.py`.
