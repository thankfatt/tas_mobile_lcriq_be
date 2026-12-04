# PHASE 6 – RECOVERY & FAULT TOLERANCE REPORT

## 1. Kết luận

Phase 6 bổ sung khả năng tự phục hồi cho Backend Integration System. Runtime có thể phát hiện session TCP/LCP bị mất, retry theo exponential backoff, đồng bộ LCP trên session mới và đọc lại trạng thái thiết bị trước khi công bố CONNECTED.

Recovery không phát lệnh điều khiển. Không tự động Start, Resume, Stop, End hoặc Delete Transaction.

## 2. File tạo/thay đổi

| File | Thay đổi | Mục tiêu |
|---|---|---|
| `api/config.py` | Thêm các cấu hình `RECONNECT_*`, `AUTO_CONNECT_ON_STARTUP` và validation | Cho phép điều chỉnh retry tại runtime |
| `api/runtime.py` | Reconnect worker, exponential backoff, health probe, state reconciliation, stale snapshot, operation lock coordination | Phục hồi connection và đọc lại state |
| `api/app.py` | FastAPI lifespan startup/shutdown, đánh dấu UNKNOWN từ HTTP/service result | Kích hoạt startup connection tùy chọn và đưa unknown outcome vào recovery |
| `simulator/server.py` | Giữ port thực tế khi khởi tạo bằng port `0` | Cho phép restart server giả lập ở đúng endpoint cũ |
| `.env.example` | Thêm biến môi trường recovery và auto-connect | Hướng dẫn cấu hình |
| `tests/api/test_recovery.py` | Thêm test restart, backoff, transaction/ticket, power failure, cancel retry và operation lock | Kiểm chứng recovery |
| `tests/api/test_api_error_contract.py` | Cập nhật kỳ vọng Start response bị mất thành unknown rồi reconcile thành ACTIVE | Kiểm thử outcome không xác định |
| `tests/unit/test_recovery_config.py` | Kiểm thử config/backoff | Đảm bảo giới hạn hợp lệ |
| `docs/PHASE6_WALKTHROUGH.md` | Tài liệu hướng dẫn bằng tiếng Việt | Hỗ trợ người mới học Python |
| `README_PHASE6.md` | Hướng dẫn cài đặt/chạy/test | Vận hành Phase 6 |

## 3. State lifecycle

Các `connection_state`:

- `DISCONNECTED`
- `CONNECTING`
- `CONNECTED`
- `RECONNECTING`
- `ERROR`

Các metadata mới trong `/api/status`:

- `desired_connected`
- `reconnect_attempts`
- `next_retry_in_seconds`
- `last_recovery_at`
- `recovery_required`
- `command_outcome_unknown`
- `recovery`
- `recovery_generation`

Snapshot cũ được giữ trong lúc mất kết nối, nhưng `stale=true`. Snapshot chỉ được coi fresh sau khi thiết bị trả dữ liệu hợp lệ.

## 4. Exponential backoff

Công thức:

`delay(n) = min(initial_delay * multiplier ** (n - 1), max_delay)`

Mặc định:

- Initial delay: 1 giây
- Maximum delay: 30 giây
- Multiplier: 2
- Maximum attempts: 0 (retry vô hạn)

Khi đạt giới hạn retry dương, runtime chuyển ERROR và chờ thao tác connect thủ công.

## 5. Reconciliation

Sau khi session mới đồng bộ:

1. Get Product ID (`0x00`).
2. Get Version (`0x26`).
3. Get Machine Status (`0x23`) nếu firmware hỗ trợ.
4. Đọc measurements và Get Delivery Status (`0x28`).
5. Đọc Delivery Code để xác định delivery active/flow active/ticket pending/transaction saved.
6. Nếu transaction saved, đọc transaction cũ nhất (`0x2A`) theo hướng non-destructive.
7. Cập nhật snapshot và timestamp sau khi đọc thành công.

Nếu Machine Status `0x23` Not Supported, runtime giữ `machine_status=null` và tiếp tục sử dụng Delivery Status `0x28`.

## 6. Unknown command outcome

Hai đường xử lý:

- TCP session đã đóng: reconnect rồi đọc lại trạng thái.
- TCP session còn hoạt động: đọc lại status/measurements/transaction trên session hiện tại trước; chỉ reconnect nếu read gặp lỗi transport.

Không gửi lại command ban đầu. `control_commands_sent` trong recovery snapshot rỗng.

## 7. Concurrency

Trước khi đóng session cũ, recovery worker chờ `DeviceOperationCoordinator.operation(...)` kết thúc. Như vậy nó không cắt ngang thao tác nhiều bước như Set Preset → Start → Verify.

Một request đã lấy tham chiếu service cũ trước lúc recovery thay session có thể nhận lỗi not-connected sau khi chờ lock; request đó không được gửi command lên session đã đóng. Request mới sẽ lấy service mới sau khi runtime publish session thành công.

## 8. Kiểm thử

Các nhóm được chạy riêng:

| Test group | Kết quả |
|---|---:|
| Unit | 32 PASS |
| Integration | 42 PASS |
| API | 30 PASS |
| **Tổng** | **104 PASS** |

Môi trường: Python 3.13.5, pytest 9.0.2, Linux.

Lưu ý: Để tránh vấn đề treo khi shutdown ở một lệnh pytest gom nhiều nhóm trên môi trường hiện tại, các nhóm đã được thực thi bằng ba lệnh tách biệt. Mỗi nhóm kết thúc thành công. Kết quả trên không phải kiểm thử phần cứng thật.

## 9. Vận hành

Trong `.env.example`, `LCR_HOST` mặc định là `127.0.0.1` để chạy an toàn với Fake LCR.iQ local. Khi kết nối thiết bị thật, chỉ đổi host sau khi xác minh IP/port từ cấu hình thiết bị.

Trong `.env`:

```env
RECONNECT_ENABLED=true
RECONNECT_INITIAL_DELAY_SECONDS=1.0
RECONNECT_MAX_DELAY_SECONDS=30.0
RECONNECT_BACKOFF_MULTIPLIER=2.0
RECONNECT_MAX_ATTEMPTS=0
AUTO_CONNECT_ON_STARTUP=false
```

`AUTO_CONNECT_ON_STARTUP=true` cho phép FastAPI thử connect khi process khởi động. Nếu thiết bị chưa sẵn sàng và lỗi là transport, API vẫn khởi động và recovery worker tiếp tục retry.

## 10. Giới hạn và việc cần xác minh

- Chưa kiểm thử với thiết bị LCR.iQ vật lý hoặc firmware cụ thể.
- Không suy ra trạng thái bơm/van chỉ từ việc TCP disconnect.
- Power failure test chỉ kiểm tra logic đọc bit Delivery Status `0x0800` trong Simulator; nó không chứng minh thiết bị thật ngắt bơm/van an toàn.
- Ticket pending được quan sát qua Delivery Code; không tự động print/clear.
- Transaction được đọc nhưng không delete trong recovery.
- Không tự Resume/Start sau reconnect.
- Cần nhà sản xuất xác nhận hành vi sau mất điện, printer workflow, transaction persistence và firmware support cho Message ID/Field liên quan.
- Hai entry point Python gốc vẫn chưa được thay thế hoàn chỉnh; deliverable cuối nằm ở Phase 8.
