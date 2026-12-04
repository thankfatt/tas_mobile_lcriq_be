# Python Code Walkthrough – Phase 6: Recovery & Fault Tolerance

Tài liệu này hướng dẫn người mới học Python hiểu cách backend phát hiện mất kết nối, thử kết nối lại và đối chiếu trạng thái LCR.iQ. Không cần có thiết bị vật lý để chạy các test với Fake LCR.iQ.

## 1. Vai trò của Phase 6

Phase 5 đã có `DeviceRuntime`, nhưng khi monitoring phát hiện lỗi, worker chỉ dừng. Phase 6 nâng cấp runtime để:

- Giữ snapshot gần nhất và đánh dấu `stale` khi dữ liệu không còn đáng tin cậy.
- Phát hiện thiết bị đóng TCP connection, kể cả khi local socket vẫn còn mở.
- Tự reconnect theo exponential backoff.
- Đồng bộ phiên LCP mới.
- Đọc lại Product ID, Version, Machine Status, Measurements, Delivery Status và Delivery Code.
- Đọc transaction cũ nhất theo điều kiện bit `transaction_saved`, nhưng không xóa transaction.
- Dùng bit Ticket Pending để biết có vé đang chờ, không tự in/xóa vé.
- Không tự Start, Resume, Stop, End hoặc Delete Transaction.

## 2. Các file cần học

| File | Vai trò |
|---|---|
| `api/config.py` | Đọc cấu hình reconnect từ `.env` |
| `api/runtime.py` | Quản lý worker, connection state, backoff và recovery |
| `api/app.py` | Gửi tín hiệu UNKNOWN từ HTTP layer về runtime |
| `simulator/server.py` | Giữ port cố định sau khi khởi chạy với port `0`, giúp restart simulator ở cùng endpoint |
| `tests/api/test_recovery.py` | Kiểm tra recovery sau device/app restart, mất điện và unknown command |

## 3. Cấu hình reconnect

Ví dụ trong `.env`:

```env
RECONNECT_ENABLED=true
RECONNECT_INITIAL_DELAY_SECONDS=1.0
RECONNECT_MAX_DELAY_SECONDS=30.0
RECONNECT_BACKOFF_MULTIPLIER=2.0
RECONNECT_MAX_ATTEMPTS=0
AUTO_CONNECT_ON_STARTUP=false
```

Ý nghĩa:

- `RECONNECT_ENABLED`: bật/tắt reconnect tự động.
- `RECONNECT_INITIAL_DELAY_SECONDS`: thời gian chờ sau lần thử thất bại đầu tiên.
- `RECONNECT_MAX_DELAY_SECONDS`: giới hạn thời gian chờ tối đa.
- `RECONNECT_BACKOFF_MULTIPLIER`: hệ số nhân thời gian chờ.
- `RECONNECT_MAX_ATTEMPTS`: `0` nghĩa là thử vô hạn; số dương giới hạn số lần thử liên tiếp.
- `AUTO_CONNECT_ON_STARTUP`: nếu true, FastAPI thử kết nối thiết bị khi process bắt đầu. Khi thiết bị chưa bật, API vẫn khởi động và worker tiếp tục retry nếu lỗi là lỗi transport.

Công thức:

```text
delay(n) = min(initial_delay * multiplier ** (n - 1), max_delay)
```

Ví dụ initial=1, multiplier=2, max=30:

| Lần thử thất bại | Thời gian chờ trước lần sau |
|---:|---:|
| 1 | 1 giây |
| 2 | 2 giây |
| 3 | 4 giây |
| 4 | 8 giây |
| 5 | 16 giây |
| 6 trở đi | 30 giây |

## 4. Luồng reconnect

```text
CONNECTED
   |
   | Read-only probe / monitoring request thất bại
   v
RECONNECTING
   |
   | Đánh dấu snapshot cũ stale; không xóa snapshot
   v
Đóng session cũ sau khi coordinator nhả operation lock
   |
   v
TCP connect + LCP synchronize
   |
   v
Đọc Product ID + Version + Machine Status
   |
   v
Đọc Measurements + Delivery Status/Code
   |
   +--> Nếu transaction_saved: đọc transaction cũ nhất, KHÔNG delete
   |
   v
Reconcile application snapshot
   |
   v
CONNECTED
```

Nếu lần thử thất bại, runtime chờ exponential backoff rồi thử lại. Nếu operator gọi `POST /api/disconnect`, worker dừng và không tiếp tục reconnect.

## 5. Vì sao có health probe khi monitoring tắt?

Thuộc tính `socket.is_connected` trong Python chỉ cho biết client còn giữ local socket object. Nó không chứng minh thiết bị ở đầu kia còn hoạt động.

Khi `MONITORING_ENABLED=false` nhưng `RECONNECT_ENABLED=true`, worker gửi một read-only `Get Delivery Status (0x28)` theo `POLL_INTERVAL_SECONDS`. Đây là command đọc trạng thái, không phải command điều khiển.

Khi monitoring bật, `refresh_snapshot()` đã thực hiện các lệnh đọc measurements và delivery status, nên không cần health probe riêng.

## 6. UNKNOWN command và reconciliation

Có hai trường hợp:

**Trường hợp A – TCP socket đã đóng:**

- Runtime phát hiện socket hỏng.
- Chuyển sang `RECONNECTING`.
- Tạo session mới, synchronize và đọc trạng thái thiết bị.

**Trường hợp B – Command trả UNKNOWN nhưng TCP socket còn hoạt động:**

- Runtime đánh dấu `recovery_required=true`.
- Worker đọc lại status/measurements/transaction trên session hiện tại.
- Chỉ reconnect nếu thao tác đọc xác nhận transport bị lỗi.

Trong cả hai trường hợp, backend không phát lại command ban đầu. Ví dụ không gửi Start lần hai chỉ vì response Start bị mất.

## 7. Reconciliation snapshot chứa gì?

`GET /api/status` có các trường mới:

- `desired_connected`: hệ thống còn mong muốn giữ connection hay không.
- `reconnect_attempts`: số lần thử trong chu kỳ reconnect hiện tại.
- `next_retry_in_seconds`: thời gian chờ trước lần retry kế tiếp.
- `last_recovery_at`: thời điểm kết nối lại gần nhất.
- `recovery_required`: có cần đối chiếu lại trạng thái command UNKNOWN hay không.
- `command_outcome_unknown`: command trước đó có outcome không xác định hay không.
- `recovery`: kết quả reconciliation mới nhất.
- `recovery_generation`: số lần reconnect thành công.

Trong `recovery`:

- `delivery_state`: trạng thái suy ra từ Delivery Code.
- `delivery_active`, `flow_active`.
- `ticket_pending`.
- `transaction_saved`.
- `oldest_transaction_sale_number` nếu transaction có thể đọc.
- `control_commands_sent`: luôn là danh sách rỗng; recovery không gửi control command.

## 8. Giải thích bằng Java/Spring Boot

| Python | Java gần tương đương |
|---|---|
| `threading.Thread` | Background `Thread` / worker |
| `threading.Event` | Cờ tín hiệu dừng như `CountDownLatch`/cancellation token |
| `threading.RLock` trong coordinator | `ReentrantLock` |
| `Event.wait(delay)` | `Thread.sleep` có thể cancel |
| `dataclass ApiSettings` | Immutable configuration object |
| `try/except` | `try/catch` |

Điểm cần nhớ: `RLock` của coordinator bảo vệ cả nghiệp vụ nhiều bước. Reconnect phải chờ lock này trước khi đóng session cũ, để không ngắt giữa `Set Preset -> Start -> Verify`.

## 9. Chạy tests

Chạy từng nhóm trong PowerShell:

```powershell
python -m pytest tests/unit -v
python -m pytest tests/integration -v
python -m pytest tests/api -v
```

Các test mới tập trung trong `tests/api/test_recovery.py`:

1. Device restart trong khi delivery đang ACTIVE.
2. Transaction/Ticket flags được reconcile mà không xóa transaction.
3. Bit power failure được đọc lại; backend không resume.
4. Operator disconnect hủy retry.
5. Hết reconnect attempts chuyển ERROR.
6. Exponential backoff có max cap.
7. Application runtime restart và đọc lại trạng thái cũ.
8. Kết nối lần đầu thất bại nhưng thiết bị xuất hiện sau đó.
9. Reconnect chờ business operation lock.
10. UNKNOWN khi socket còn sống được reconcile mà không reconnect không cần thiết.
11. FastAPI auto-connect khi `AUTO_CONNECT_ON_STARTUP=true`.

## 10. Giới hạn

- Simulator chỉ kiểm thử logic phần mềm và các bit LCP đã mô hình hóa; không chứng minh hành vi vật lý của bơm/van.
- Machine Status `0x23` có thể không được một số firmware hỗ trợ; runtime vẫn có thể dùng Delivery Status `0x28`.
- Việc đọc transaction trong recovery chỉ đọc oldest record, không xóa.
- Ticket Pending được nhận diện từ Delivery Code; recovery không in hoặc clear ticket.
- Không tự động Resume/Start sau reconnect.
- Chưa xác nhận với thiết bị LCR.iQ thật hoặc firmware cụ thể của dự án.
