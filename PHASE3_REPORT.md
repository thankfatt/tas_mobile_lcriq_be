# Báo cáo Phase 3 – Fake LCR.iQ Simulator

## 1. Kết quả

Đã xây dựng TCP server giả lập thiết bị LCR.iQ dùng trực tiếp `lcp.protocol`, `lcp.stream_parser` và `lcp.client` của Phase 2.

- Unit tests Phase 2: vẫn giữ nguyên.
- Integration tests Phase 3: thêm kiểm tra Client ↔ Fake Device.
- Simulator dùng TCP/LCP frame, không trả JSON thay cho LCP.
- `DeviceState` giữ state vận hành, field, transaction và ticket.
- Fault injection hỗ trợ tình huống mạng/protocol có chủ đích.
- JSON state file giúp nạp lại transaction sau khi tạo simulator mới.

## 2. File thêm mới

| File | Trách nhiệm | Lý do |
|---|---|---|
| `simulator/server.py` | TCP listener, nhận stream, parse request, dispatch và gửi response | Giả lập LCR device trên TCP/LCP |
| `simulator/state.py` | Delivery Code/Status, fields, preset, transactions, ticket và persistence | Tách state khỏi network handler |
| `simulator/faults.py` | Fault rules one-shot | Kiểm thử timeout, reset, response sai, Busy |
| `simulator/__main__.py` | CLI entry point | Chạy bằng `python -m simulator` |
| `tests/integration/conftest.py` | Fixture server/client | Tái sử dụng kết nối trong test |
| `tests/integration/test_simulator_protocol.py` | Message ID và business lifecycle | Xác nhận cấu trúc payload/response |
| `tests/integration/test_fault_injection.py` | Faults và UNKNOWN outcome | Xác nhận xử lý lỗi thực tế |
| `tests/integration/test_raw_tcp_stream.py` | Partial request và duplicate ID | Kiểm tra TCP stream boundary và dedup |
| `tests/integration/test_device_restart.py` | Crash/restart và power-failure flag | Kiểm tra state sau sự cố |
| `tests/integration/test_simulator_persistence.py` | JSON state và listener restart | Kiểm tra transaction persistence |
| `docs/PHASE3_WALKTHROUGH.md` | Hướng dẫn học code tiếng Việt | Hỗ trợ người mới học Python |
| `README_PHASE3.md` | Hướng dẫn cài đặt, chạy và test | Hướng dẫn sử dụng simulator |
| `legacy/*` | Bản sao source ban đầu | Để đối chiếu, không được import trong Phase 3 |

## 3. Message ID đã mô phỏng

`0x00`, `0x20`, `0x21`, `0x23`, `0x24`, `0x26`, `0x27`, `0x28`, `0x2A`, `0x2B`, `0x2C`, `0x2D`, `0x40`, `0x41`, và legacy queued request `0x7D`/`0x7E`.

Các response layout chính căn cứ tài liệu Revision L:

- Product ID / field / set field: trang 16.
- Machine Status / Issue Command: trang 17.
- Version / Security: trang 18.
- Delivery Status: trang 19.
- Transaction Record: trang 20.
- Ticket Lines / Extended Field Data: trang 21.
- Set Extended Field: trang 22.
- Check Request / Abort Request: trang 24.
- Delivery Code: trang 13 và 57.
- Delivery Status: trang 14 và 58.
- Return Codes: trang 61–62.

## 4. Fault injection đã có

| Fault | Mục tiêu test |
|---|---|
| `delay_response` | Delayed response nhưng hợp lệ |
| `partial_response` | Client gom nhiều TCP reads thành một LCP response |
| `drop_response` | Device thực thi command nhưng client timeout |
| `reset_connection` | Device đóng TCP sau khi xử lý command |
| `corrupt_crc` | Client từ chối response có CRC sai |
| `wrong_address` | Client từ chối response sai địa chỉ |
| `wrong_sequence` | Client từ chối response sai Message Identifier |
| `not_supported` | Client nhận status Not Supported |
| `busy_once` | Client nhận Busy; Check Request lấy response sau delay |

Ngoài fault one-shot, `FakeLCRServer.crash()` đóng active TCP sessions; `restart()` mở listener lại. State được giữ trong object nếu dùng lại `DeviceState`.

## 5. Business behavior mô phỏng

### Start

Command `0x24 0x00`:

- Bị từ chối bằng RC 121 nếu `TICKET_PENDING` đang bật (bảng Return Codes trang 62).
- Nếu hợp lệ, tăng Sale Number, bật `DELIVERY_ACTIVE` và `FLOW_ACTIVE`.

### Stop/Pause

Command `0x24 0x01`:

- Giữ `DELIVERY_ACTIVE`.
- Tắt `FLOW_ACTIVE`.
- Bật `DEL_STATUS_STOP_REQUEST`.

Điều này phản ánh sự khác biệt Flow Active và Delivery Active trong tài liệu.

### End

Command `0x24 0x02` hoặc `0x24 0x06`:

- Tắt Active/Flow.
- Bật End Request.
- Sinh transaction sample.
- Bật Transaction Saved.
- Mặc định bật Ticket Pending.

Thời điểm và quy trình in ticket thực tế cần xác minh với thiết bị/printer. `DeviceState.complete_ticket_print()` chỉ là admin hook của simulator, không phải LCP command.

## 6. Kiểm thử đã chạy

Lệnh:

```bash
python -m compileall -q lcp simulator tests
python -m pytest -v
```

Kết quả lần chạy cuối:

```text
46 passed in 11.96s
```

Bao gồm 24 unit tests Phase 2 và 22 integration tests Phase 3. Tests đã chạy trong môi trường hiện tại với Python 3.13.5, pytest 9.0.2 trên Linux. Chưa chạy trên Windows và chưa kết nối thiết bị vật lý.

## 7. Kịch bản quan trọng được kiểm chứng

1. Client đồng bộ LCP.
2. Client gửi Start (`0x24 0x00`).
3. Fake Device xử lý Start, bật `DELIVERY_ACTIVE`.
4. Fault `drop_response` khiến simulator không gửi response.
5. Client timeout và raise `CommandOutcomeUnknownError`.
6. Client reconnect và synchronize session mới.
7. Client đọc Get Delivery Status (`0x28`).
8. Client thấy `DELIVERY_ACTIVE` vẫn bật.
9. Client không gửi lại Start.

Kịch bản này kiểm tra đúng nguyên tắc không tự retry command có thể gây tác động lặp.

## 8. Giới hạn/giả định cần nói rõ

1. Đây là simulator phần mềm, không phải firmware clone.
2. Start/Stop/End chuyển state đồng bộ/immediate để test dễ lặp lại; timing thiết bị thật chưa được đo.
3. Ticket Pending sau End là quy ước giả lập căn cứ quy tắc pending ticket; quy trình printer thật chưa được triển khai.
4. `complete_ticket_print()` là thao tác nội bộ test.
5. Field 39 mặc định 2 trong sample; không áp dụng cho mọi thiết bị.
6. Transaction table trang 20 ghi total `0x2F` nhưng các field có offset kết thúc tại `0x29`; simulator thêm 6 byte 0 chưa được tài liệu định nghĩa. Cần xác minh/packet capture.
7. Simulator chỉ có một master connection tại một thời điểm.
8. Chưa mô phỏng toàn bộ Message ID hoặc field trong tài liệu.
9. Power failure test chỉ mô phỏng bit `0x0800` khi thời gian >=15 giây theo trang 58; không khẳng định thiết bị vật lý sẽ dừng bơm/đóng van như thế nào.
10. Chưa tích hợp simulator vào `lcp_reader.py` hoặc HTTP API.

## 9. Trạng thái Phase 3

**Hoàn thành phần simulator và integration test.** Chưa chuyển sang Phase 4. Hai file gốc vẫn được giữ nguyên trong thư mục `legacy/` để đối chiếu.
