# Phase 3 – Fake LCR.iQ TCP/LCP Simulator

## 1. Mục tiêu

Phase 3 tạo một TCP server giả lập thiết bị LCR.iQ để kiểm thử `LCPClient` của Phase 2 mà không cần phần cứng thật.

Simulator:

- Nhận TCP byte stream và tách frame bằng `LCPStreamParser`.
- Kiểm tra command/session cơ bản.
- Trả response LCP bằng `build_lcp_message` của Phase 2.
- Giữ trạng thái delivery, field, transaction và ticket.
- Cho phép tạo lỗi có chủ đích (fault injection).
- Có thể lưu state vào JSON để transaction còn lại sau khi tạo lại simulator.

**Lưu ý:** Simulator là mô hình kiểm thử phần mềm, không phải bản sao firmware của Liquid Controls và không chứng minh hành vi an toàn vật lý.

## 2. Cấu trúc project

```text
lcr_iq_phase3/
├── lcp/                         # Reuse LCP/TCP modules from Phase 2
├── simulator/
│   ├── __main__.py              # `python -m simulator`
│   ├── server.py                # TCP server + message dispatcher
│   ├── state.py                 # Device/Delivery/Transaction/Ticket state
│   └── faults.py                # One-shot fault injection
├── tests/
│   ├── unit/                    # Phase 2 protocol/client tests
│   └── integration/             # Phase 3 client <-> simulator tests
├── docs/
│   └── PHASE3_WALKTHROUGH.md
├── legacy/                      # Original uploaded files, unchanged
├── requirements.txt
├── README_PHASE2.md
├── README_PHASE3.md
└── PHASE3_REPORT.md
```

## 3. Cài đặt trên Windows PowerShell

Mở terminal trong thư mục project:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Nếu PowerShell chặn activate script, có thể chạy lệnh này cho cửa sổ hiện tại:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 4. Khởi chạy Fake LCR.iQ

Mặc định simulator chỉ bind vào loopback `127.0.0.1`, không mở cổng ra mạng LAN:

```powershell
python -m simulator --host 127.0.0.1 --port 10000
```

Để lưu state và transaction qua lần tạo lại simulator:

```powershell
python -m simulator --host 127.0.0.1 --port 10000 --state-file .\data\fake_lcr_state.json
```

Dừng server bằng `Ctrl+C`.

Không bind `0.0.0.0` trên mạng công ty hoặc mạng công cộng trừ khi đã được IT cho phép và có biện pháp kiểm soát truy cập. Simulator không có authentication.

## 5. Kết nối bằng LCPClient

Mở terminal thứ hai, vẫn ở thư mục project:

```powershell
python
```

Ví dụ tương tác:

```python
from lcp.client import LCPClient

client = LCPClient(
    host="127.0.0.1",
    port=10000,
    to_node=250,
    from_node=254,
)

client.connect()
product = client.synchronize()
print("Product ID response:", product.payload.hex(" "))

status = client.send_command(bytes([0x28]))
print("Delivery Status:", status.payload.hex(" "))

machine = client.send_command(bytes([0x23]))
print("Machine Status:", machine.payload.hex(" "))

client.disconnect()
```

Mỗi TCP session phải gọi `synchronize()` trước command thông thường. Đây là quy tắc được mô tả trong phần status byte của tài liệu LCP.

## 6. LCP Message ID được mô phỏng

| Message ID | Chức năng | Response layout theo tài liệu |
|---|---|---|
| `0x00` | Get Product ID / initial sync payload | `rc + productID + ASCIIZ name` |
| `0x20` | Get Field Data | `rc + devStatus + fieldData` |
| `0x21` | Set Field Data | `rc + devStatus` |
| `0x23` | Get Machine Status | `rc + devStatus + printerStatus + delStatus(US) + delCode(US)` |
| `0x24` | Issue Command | `rc + devStatus` |
| `0x26` | Get Version Number | `rc + devStatus + major + minor` |
| `0x27` | Get Security Level | `rc + devStatus + security` |
| `0x28` | Get Delivery Status | `rc + devStatus + delStatus(US) + delCode(US)` |
| `0x2A` | Get oldest Transaction | transaction record |
| `0x2B` | Delete oldest Transaction | `rc` |
| `0x2C` | Get First Ticket Line | `rc + ASCIIZ ticketText` |
| `0x2D` | Get Next Ticket Line | `rc + ASCIIZ ticketText` |
| `0x40` | Get Extended Field Data | `rc + devStatus + fieldData` |
| `0x41` | Set Extended Field Data | `rc + devStatus` |
| `0x7D` | Check Request (legacy queued request flow) | response của request queued hoặc RC/status tương ứng |
| `0x7E` | Abort Request (legacy queued request flow) | `rc`/status tương ứng |

Các response length và trường chính được đối chiếu với tài liệu Revision L, trang 16–24. Status bits được đối chiếu trang 3, delivery flags trang 13–14 và 57–58.

Các message `0x22` (Print Text), `0x29` (Activate Pump & Print), `0x7A` (Get LCR.iQ Field Parameters) và những message khác trong tài liệu chưa được mô phỏng trong Phase 3. Simulator trả status `Not Supported` cho message chưa triển khai.

### Field sample

Simulator khai báo các field phục vụ MVP:

| Field | Ý nghĩa | Kiểu giả lập |
|---|---|---|
| 0 | Product Number | 1 byte |
| 2 | Gross Quantity | signed 32-bit VOLUME raw |
| 3 | Net Quantity | signed 32-bit VOLUME raw |
| 4 | Flow Rate | signed 32-bit VOLUME raw |
| 5 | Gross Preset | signed 32-bit VOLUME raw |
| 6 | Net Preset | signed 32-bit VOLUME raw |
| 7 | Temperature | IEEE-754 float32 |
| 22 | Sale Number | signed 32-bit |
| 39 | Decimal setting | 1 byte, sample default = 2 |
| 89 / 90 | Delivery Start / Finish | ASCIIZ text |
| 262 / 263 | Last Gross / Net Quantity | signed 32-bit VOLUME raw |

Field Number và kiểu dữ liệu được căn cứ vào bảng Field Numbers trong tài liệu. Giá trị Field 39 = 2 chỉ là dữ liệu khởi tạo sample của simulator, không khẳng định cấu hình mọi thiết bị.

## 7. Delivery simulation

`Issue Command 0x24`:

- Command `0x00`: Start. Simulator tăng Sale Number, bật `DELIVERY_ACTIVE` và `FLOW_ACTIVE`.
- Command `0x01`: Pause. Simulator giữ `DELIVERY_ACTIVE`, tắt `FLOW_ACTIVE` và bật `DEL_STATUS_STOP_REQUEST`.
- Command `0x02` hoặc `0x06`: End. Simulator tắt Active/Flow, bật `DEL_STATUS_END_REQUEST`, sinh một transaction và bật `TRANSACTION_SAVED`.

Sau End, mặc định simulator bật `TICKET_PENDING`. Theo tài liệu trang 13, ticket pending phải được xóa sau khi in ticket cuối thành công; tài liệu cũng nói command mới bị bỏ qua nếu pending ticket tồn tại (Return Code 121, trang 62).

Để mô phỏng printer đã in thành công, dùng admin method trong test/in-process Python:

```python
state.complete_ticket_print()
```

Đây là thao tác nội bộ simulator, **không phải LCP Message ID**. Phần điều khiển printer và in ticket vật lý chưa được xác minh trong phạm vi này.

### Transaction record length

Tài liệu trang 20 ghi tổng response của Message `0x2A` là `0x2F` bytes, trong khi các trường có offset được liệt kê kết thúc tại byte `0x29`. Simulator trả 6 byte cuối bằng `0x00` để đạt tổng length `0x2F`; đây là cách lấp byte chưa được tài liệu mô tả, cần packet capture hoặc xác nhận từ nhà sản xuất trước khi dùng làm oracle cho phần cứng thật.

## 8. Fault injection

Fault là one-shot (dùng một lần khi request khớp). Có thể thêm trong Python:

```python
from simulator import DeviceState, FakeLCRServer

state = DeviceState()
server = FakeLCRServer("127.0.0.1", 10000, state=state)
server.start()

# Thiết bị nhận Start và cập nhật state, nhưng không gửi response.
server.inject_fault(
    "drop_response",
    command_id=0x24,
    command_byte=0x00,
)
```

Các loại fault:

| Fault | Hành vi |
|---|---|
| `delay_response` | Chờ trước khi gửi response |
| `partial_response` | Chia một response thành nhiều lần send |
| `drop_response` | Xử lý command nhưng bỏ response |
| `reset_connection` | Xử lý command rồi đóng TCP connection |
| `corrupt_crc` | Làm sai byte CRC trong response |
| `wrong_address` | Trả response với destination address sai |
| `wrong_sequence` | Trả response với Message Identifier sai |
| `not_supported` | Trả status flag Not Supported |
| `busy_once` | Trả Busy, giữ command chờ và cho phép Check Request kiểm tra sau delay |

`FakeLCRServer.crash()` đóng mọi TCP session để mô phỏng device shutdown. `restart()` khởi động lại listener. Nếu dùng lại cùng `DeviceState`, state trong RAM được giữ. Nếu tạo `DeviceState` mới với cùng `state_file`, simulator nạp transaction/state từ JSON.

Đóng TCP session không tự động xóa `DELIVERY_ACTIVE`. Đây là chủ ý để kiểm thử trường hợp mất kết nối không đồng nghĩa delivery đã dừng.

## 9. Automated tests

Chạy tất cả Unit + Integration tests:

```powershell
python -m pytest -v
```

Chỉ chạy unit tests của Phase 2:

```powershell
python -m pytest tests/unit -v
```

Chỉ chạy integration tests Phase 3:

```powershell
python -m pytest tests/integration -v
```

Integration tests kiểm tra:

- LCP synchronization và Product ID.
- Get Machine Status / Delivery Status.
- Get/Set Field và Extended Field.
- Preset, Start, Stop, End.
- Transaction retrieval/delete/end-of-list.
- Ticket first/next line.
- Ticket pending ngăn Start.
- TCP partial request/response.
- Duplicate Message Identifier không thực thi Start lần hai.
- Busy, Check Request, Abort Request.
- Delayed response, dropped response, connection reset.
- CRC/address/sequence sai.
- UNKNOWN outcome sau khi Start đã được áp dụng.
- Reconnect và đọc lại trạng thái mà không gửi Start lặp.
- Device shutdown/restart và transaction persistence.
- Power failure bit mô phỏng theo tài liệu.

## 10. Giới hạn và xác minh cần thiết

1. Không có thiết bị LCR.iQ vật lý để đối chiếu packet capture.
2. Thời điểm chuyển trạng thái Start/Stop/End là đồng bộ tức thời theo quy ước simulator; timing thực tế phụ thuộc firmware.
3. Ticket pending sau End được mô hình hóa mặc định; cơ chế printer thật chưa được điều khiển.
4. `complete_ticket_print()` là admin test hook, không phải LCP command.
5. Chỉ triển khai một tập field cần cho MVP; field widths/permissions cần xác minh với model/firmware.
6. `0x22`, `0x29`, `0x7A` và nhiều message khác chưa được mô phỏng.
7. Power failure simulation chỉ bật bit theo mô tả tài liệu trang 58; không chứng minh cách bơm/van hoạt động vật lý.
8. Simulator chỉ cho một TCP master connection tại một thời điểm.
9. Simulator không có authentication; chỉ bind `127.0.0.1` theo mặc định.
10. Phase 3 chưa tích hợp simulator với HTTP API hoặc hai file Python gốc.
