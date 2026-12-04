# Báo cáo Phase 4 – Business Services

## 1. Kết quả

Phase 4 bổ sung tầng nghiệp vụ trên LCP Client và Fake LCR.iQ Simulator của Phase 2–3.

- `DeviceService`: nhận diện thiết bị, đọc version/security, machine/delivery status, fields và measurements.
- `DeliveryService`: kiểm tra điều kiện, ghi preset, Start, Pause/Stop, End và xác minh trạng thái.
- `TransactionService`: đọc transaction cũ nhất, đọc last delivery details, acknowledge/delete có xác nhận và đọc ticket.
- `DeviceOperationCoordinator`: khóa thao tác ở cấp nghiệp vụ, không chỉ từng packet.
- `LCRIntegrationServices`: composition root khởi tạo các service dùng chung một LCP client/coordinator.
- Điều chỉnh Fake Simulator: TCP session mới chờ có giới hạn để handler của session cũ nhả single-master lock, khắc phục race condition được phát hiện trong kiểm thử reconnect.
- Có unit tests và integration tests chạy với Fake LCR.iQ.

Hai file gốc `lcp_console.py` và `lcp_reader.py` vẫn chưa được thay thế. Bản gốc được giữ trong `legacy/` để đối chiếu; Phase 4 chưa thực hiện HTTP API integration.

## 2. Kiến trúc mới

```text
ReactJS / HTTP API (Phase 5)
          |
          v
  Business Services (Phase 4)
   |          |            |
   v          v            v
Device     Delivery    Transaction
Service    Service      Service
   \          |            /
    \         |           /
     +-- DeviceOperationCoordinator --+
                         |
                         v
                     LCPClient
                         |
                    TCP + LCP
                         |
                  LCR.iQ / Simulator
```

`LCPClient` giữ trách nhiệm protocol/TCP. Service không tự tạo socket, không tự build frame LCP và không trực tiếp đọc TCP.

## 3. File mới

| File | Trách nhiệm |
|---|---|
| `services/constants.py` | Message ID, field number, command và bit definitions theo tài liệu |
| `services/exceptions.py` | Lỗi ở tầng business service |
| `services/models.py` | Dataclass kết quả/DTO bất biến |
| `services/coordinator.py` | Tuần tự hóa thao tác nhiều bước tới cùng thiết bị |
| `services/_base.py` | Kiểm tra kết nối và Return Code dùng chung |
| `services/device_service.py` | Product ID, version, security, status, field, measurements |
| `services/delivery_service.py` | Preset, Start, Pause/Stop, End, validation |
| `services/transaction_service.py` | Transaction, last delivery fields, ticket |
| `services/integration.py` | Khởi tạo và đóng các service dùng chung client |
| `tests/integration/test_business_services.py` | Kiểm thử service với Fake LCR.iQ |
| `tests/unit/services/test_models_and_coordinator.py` | Kiểm thử model và operation lock |
| `docs/PHASE4_WALKTHROUGH.md` | Hướng dẫn học service bằng tiếng Việt |
| `README_PHASE4.md` | Hướng dẫn chạy Phase 4 |

## 4. Các nghiệp vụ được triển khai

### Device

- `0x00`: Get Product ID.
- `0x23`: Get Machine Status.
- `0x26`: Get Version Number.
- `0x27`: Get Security Level.
- `0x28`: Get Delivery Status.
- `0x20` / `0x40`: Get Field / Get Extended Field.
- Monitoring measurements đọc Field 2, 3, 4, 7 và Field 39.

Các cấu trúc response được kiểm tra độ dài và Return Code trước khi chuyển thành model.

### Delivery

- Preset Gross Field 5 và Net Field 6.
- Dùng Field 39 để chuyển volume hiển thị sang raw signed 32-bit. Ví dụ decimals=2: 12.34 -> raw 1234.
- Trước Start, kiểm tra Delivery Active/Beginning/Queued, Ticket Pending và các bit lỗi bắt đầu được tài liệu mô tả.
- Start dùng Message `0x24 0x00`.
- Pause/Stop dùng `0x24 0x01`.
- End dùng `0x24 0x02`.
- Kiểm tra trạng thái sau command; không xem TCP send thành công là command thành công.
- RC 38 (decimal) được xử lý là queued.
- LCP BUSY được tiếp tục bằng Check Request `0x7D`, không gửi lại command nghiệp vụ.
- Nếu vẫn BUSY sau giới hạn kiểm tra, trả `QUEUED`; không phát command mới. Có thể tiếp tục bằng `check_delayed_request()` hoặc yêu cầu hủy bằng `abort_delayed_request()` qua integration facade.
- Nếu command đã gửi nhưng mất response, trả `UNKNOWN`; không tự retry.

### Transaction và Ticket

- `0x2A` chỉ lấy transaction cũ nhất.
- RC 125 báo hết transaction list.
- Việc đọc không tự xóa transaction.
- Delete `0x2B` chỉ chạy qua `acknowledge_oldest_transaction(expected_sale_number)` sau khi đọc và so sánh sale number.
- Nếu mất response sau Delete, trả `UNKNOWN`, không gửi lại.
- Ticket dùng `0x2C` rồi `0x2D`; parser lấy text từ byte sau RC (offset 1), tránh bỏ mất ký tự đầu.
- Đọc ticket không tự clear Ticket Pending.
- `TicketDocument.truncated` thông báo khi dừng vì `max_lines`.

## 5. Các quy tắc bảo vệ dữ liệu

1. Không xóa transaction chỉ vì frontend đọc lịch sử.
2. Không tự retry Start/Stop/End/Delete khi `CommandOutcomeUnknownError` xảy ra.
3. Không coi Flow Active tắt là Delivery đã kết thúc. Delivery Active có thể vẫn bật trong trạng thái Pause.
4. Không tự clear Ticket Pending khi đọc ticket. Tài liệu gắn việc clear cờ này với in ticket thành công; chưa có LCP command print/clear tổng quát được xác nhận trong Phase 4.
5. Tất cả service dùng cùng một `DeviceOperationCoordinator` qua `LCRIntegrationServices`.
6. `disconnect()` chờ thao tác nghiệp vụ đang giữ coordinator hoàn tất rồi mới đóng socket.

## 6. Kiểm thử

Lệnh đã chạy:

```bash
python -m compileall -q lcp simulator services tests
python -m pytest -q
```

Kết quả lần chạy cuối:

```text
69 passed in 23.63s
```

Phân bổ:

- Phase 2 protocol/client unit tests: 24.
- Phase 3 simulator integration tests: 22.
- Phase 4 business service tests: 23.

Các tình huống Phase 4 có kiểm thử: read identity/version/status, decimal scaling, preset, Start/Pause/End, Ticket Pending block, BUSY/Check Request, command UNKNOWN không retry, transaction read/delete an toàn, ticket line parsing, last delivery details và coordinator serialization.

Đã kiểm thử bằng Python 3.13.5, pytest 9.0.2 trên Linux trong môi trường hiện tại. Chưa xác minh trên Windows và chưa kết nối thiết bị vật lý.

## 7. Căn cứ tài liệu LCP Revision L

- Product ID, Get/Set Field: trang 16.
- Machine Status và Issue Command: trang 17.
- Version và Security Level: trang 18.
- Delivery Status: trang 19.
- Transaction / Delete Transaction: trang 20.
- Ticket lines và Extended Fields: trang 21–22.
- RC 38 (queued), RC 120/121, RC 125: trang 61–62.
- Delivery Code Bits: trang 13 và 57.
- Delivery Status Bits: trang 14 và 58.
- Field 39 (Decimals): trang 29.
- Field 89/90: trang 32.
- Field 262/263: trang 36.

### Lưu ý về Transaction Record

Tài liệu trang 20 ghi tổng payload là `0x2F` bytes, nhưng các offset/size liệt kê từ RC tới date/time chỉ mô tả 41 bytes. Simulator Phase 3 giữ 6 byte cuối bằng zero để đạt tổng chiều dài đã ghi; `TransactionService` parse các field có offset được mô tả và giữ toàn bộ raw payload để đối chiếu. Sáu byte này chưa được gán ý nghĩa.

## 8. Giới hạn còn lại

- Chưa xây HTTP API / schema cho ReactJS (Phase 5).
- Chưa có persistent operation journal hoặc recovery workflow hoàn chỉnh (Phase 6).
- Chưa xác minh timing/state transitions với LCR.iQ thật.
- Field 39 và các field LCR.iQ cụ thể cần được kiểm tra trên đúng model/firmware.
- Ticket read không thay thế thao tác in ticket và không clear Ticket Pending.
- Không khẳng định hành vi vật lý của pump/valve khi mất điện.

## 9. Trạng thái

**Phase 4 hoàn thành trên Fake LCR.iQ với 69/69 tests PASS.** Hai file Python gốc chưa được thay thế; bước tiếp theo là Phase 5 – HTTP API.
