# Python Code Walkthrough – Phase 4 Business Services

Tài liệu này dành cho người có nền tảng Java/Spring Boot nhưng mới học Python.

## 1. Tổng quan: tại sao cần Service Layer?

Trong Phase 2, `LCPClient` chịu trách nhiệm TCP + LCP. Nó biết cách gửi bytes, nhận response, kiểm tra CRC/sequence và báo lỗi protocol. Nhưng nó không nên tự quyết định:

- Có được Start delivery hay không.
- Cần block Start khi Ticket Pending.
- Dùng Field 39 để chuyển volume sang raw.
- Khi nào coi Pause đã được xác nhận.
- Khi nào transaction được phép xóa.

Đó là trách nhiệm của Business Services.

So sánh với Spring Boot:

```text
Spring REST Controller -> Service -> Repository/Client

Future Phase 5 API -> Device/Delivery/Transaction Service -> LCPClient -> TCP/LCP
```

## 2. `services/integration.py` – Composition root

`LCRIntegrationServices` tạo một `DeviceOperationCoordinator` và truyền cùng object đó cho cả ba service:

```python
self.coordinator = DeviceOperationCoordinator()
self.device = DeviceService(client, self.coordinator)
self.delivery = DeliveryService(client, self.device, self.coordinator)
self.transactions = TransactionService(client, self.coordinator, self.device)
```

Ý nghĩa: ba service chia sẻ cùng một khóa. Nếu mỗi service tự tạo lock riêng, các service không biết service khác đang dùng thiết bị.

Java analogy: cấu hình nhiều `@Service` bean để chúng cùng dùng một singleton coordinator bean.

## 3. `services/coordinator.py` – `RLock`

```python
with self.coordinator.operation("start_delivery"):
    ...
```

`with` đảm bảo lock được nhả kể cả khi code phát sinh exception.

Java analogy: `ReentrantLock.lock()` kết hợp `try/finally unlock()`. `RLock` cho phép cùng thread lấy lại lock lần nữa; điều này cần thiết khi `DeliveryService` gọi `DeviceService` trong khi đã giữ operation lock.

Khóa này khác `_command_lock` trong `LCPClient`:

- `_command_lock`: bảo vệ một cặp send/receive.
- `DeviceOperationCoordinator`: bảo vệ toàn bộ chuỗi nghiệp vụ có nhiều command.

Ví dụ Start gồm đọc trạng thái -> ghi preset -> gửi Start -> đọc xác minh. Không được để polling chen vào giữa chuỗi này.

## 4. `services/device_service.py`

Các method quan trọng:

| Method | Message ID | Ý nghĩa |
|---|---|---|
| `get_product_identity()` | `0x00` | Product ID và tên thiết bị |
| `get_machine_status()` | `0x23` | Device, printer, delivery status/code |
| `get_version()` | `0x26` | Major/minor version |
| `get_security_level()` | `0x27` | Security level |
| `get_delivery_status()` | `0x28` | Trạng thái delivery |
| `get_field()` | `0x20` | Field number 1 byte |
| `get_extended_field()` | `0x40` | Field number 2 byte |
| `get_measurements()` | Nhiều message | Monitoring fields |

### Vì sao dùng `struct.unpack()`?

Ví dụ:

```python
value = struct.unpack(">i", raw)[0]
```

- `>` nghĩa là Big-Endian.
- `i` nghĩa là signed 32-bit integer.
- `[0]` lấy số đầu tiên từ tuple mà `struct.unpack()` trả về.

Java tương đương về ý tưởng:

```java
ByteBuffer.wrap(raw)
    .order(ByteOrder.BIG_ENDIAN)
    .getInt();
```

### Vì sao dùng `Decimal` cho volume?

Volume là số nguyên raw có phần thập phân ngầm định theo Field 39. Service dùng:

```python
Decimal(raw_value) / (Decimal(10) ** decimals)
```

Thay vì float để tránh sai số dấu phẩy động trong dữ liệu số lượng. Java analogy là `BigDecimal`.

## 5. `services/delivery_service.py`

### 5.1. Set Preset

`set_preset(value, field_number)` thực hiện:

1. Chỉ chấp nhận Field 5 (Gross) hoặc Field 6 (Net).
2. Đọc Delivery Status.
3. Không ghi preset nếu delivery đang ACTIVE/BEGINNING/QUEUED.
4. Đọc Field 39 để biết số chữ số thập phân.
5. Chuyển số hiển thị sang raw signed 32-bit.
6. Gửi `0x21 + field number + 4 byte value`.
7. Kiểm tra Return Code.

Ví dụ decimals=2:

```text
Giá trị hiển thị 12.34
12.34 × 10² = 1234
1234 được đóng gói thành signed 32-bit Big-Endian
```

### 5.2. Start

Luồng logic:

```text
Read Delivery Status
        |
        v
Ticket Pending? ---- yes ---> REJECTED
        |
        no
        v
Already Active/Queued/Beginning? -- yes --> REJECTED
        |
        no
        v
Blocking Delivery Status bits? -- yes --> REJECTED
        |
        no
        v
Optional Set Preset
        |
        v
Issue Command 0x24 / 0x00
        |
        v
Read Delivery Status again
        |
        v
Confirm DELIVERY_ACTIVE -> ACTIVE
```

Tài liệu Revision L nói một delivery mới không thể bắt đầu khi Ticket Pending đang bật. Service kiểm tra Delivery Code bit `0x0001` trước khi gửi Start.

### 5.3. Pause không có nghĩa End

Khi Pause:

- `DELIVERY_ACTIVE` có thể vẫn bật.
- `FLOW_ACTIVE` tắt.
- `STOP_REQUEST` có thể bật.

Vì vậy không được coi `FLOW_ACTIVE=0` là delivery đã kết thúc.

### 5.4. UNKNOWN

Nếu Start đã được gửi nhưng response bị mất, server không biết chắc thiết bị đã thực hiện command hay chưa. Service trả `UNKNOWN`, không gửi lại Start. Phải reconnect và đọc trạng thái trước khi quyết định bước tiếp.

### 5.5. BUSY

Nếu LCP response có BUSY status flag, `LCPClient` raise `DeviceBusyError`. Service chỉ gửi Check Request `0x7D` để hỏi kết quả request delayed. Nó không phát lại command gốc. Nếu request vẫn BUSY sau giới hạn kiểm tra, kết quả là `QUEUED`. Lúc đó có thể gọi `services.check_delayed_request()` để tiếp tục hỏi request đang chờ, hoặc `services.abort_delayed_request()` nếu thực sự muốn yêu cầu hủy. Cả hai đều không gửi lại payload command ban đầu.

## 6. `services/transaction_service.py`

### 6.1. Vì sao chỉ đọc transaction cũ nhất?

Message `0x2A` trong tài liệu không có tham số index; nó trả transaction cũ nhất. Đọc lại mà không delete sẽ trả cùng record. Vì vậy không giả vờ rằng một lệnh `0x2A` có thể lấy danh sách tùy ý.

### 6.2. Parse transaction

Service parse các offset được liệt kê ở trang 20 của tài liệu:

- Temperature: offset 1, 4 bytes float.
- Customer ID: offset 5, 4 bytes unsigned.
- Sale Number: offset 9, 4 bytes signed.
- Gross: offset 13, 4 bytes VOLUME.
- Net: offset 17, 4 bytes VOLUME.
- Status: offset 21, 2 bytes.
- Decimals: offset 25, 1 byte.
- Date/time: offset 29, 12 bytes ASCII.

Tài liệu ghi total `0x2F`, trong khi các offset field được nêu đến hết byte 40 (41 bytes). Service parse phần field đã định nghĩa và giữ `raw_payload` để kiểm tra; không gán ý nghĩa tự nghĩ cho các byte dư.

### 6.3. Delete an toàn

Không có auto-delete trong `get_oldest_transaction()`. Khi cần xóa:

```python
record = services.transactions.get_oldest_transaction()
if record:
    result = services.transactions.acknowledge_oldest_transaction(
        record.sale_number
    )
```

Service đọc lại record, so sánh sale number, sau đó mới gửi `0x2B`. Nếu response bị mất, nó trả `UNKNOWN` và không gửi lại Delete.

### 6.4. Ticket

Theo trang 21, mỗi response ticket là `[rc][ticketText ASCIIZ]`. Text bắt đầu từ offset 1. `read_ticket()` lấy `0x2C` cho dòng đầu, sau đó gọi `0x2D` cho các dòng tiếp theo.

Đọc ticket không đồng nghĩa in ticket. Không có hành động LCP clear Ticket Pending được tự suy ra từ thao tác đọc text.

## 7. Chạy test

```powershell
python -m pytest tests/unit/services -v
python -m pytest tests/integration/test_business_services.py -v
python -m pytest -v
```

Tests integration khởi động Fake LCR.iQ trên loopback, không cần thiết bị vật lý.

## 8. Bài tập tự kiểm tra

1. Vì sao `DeviceOperationCoordinator` phải được chia sẻ giữa `DeviceService` và `DeliveryService`?
2. Nếu Delivery Active đang bật nhưng Flow Active tắt, trạng thái có thể là gì? Tại sao?
3. Vì sao `acknowledge_oldest_transaction()` cần `expected_sale_number`?
4. Nếu command Start bị timeout sau khi gửi, tại sao không retry ngay?
5. Field 39 ảnh hưởng thế nào đến cách đóng gói preset?

## 9. Những việc chưa nằm trong Phase 4

- Chưa viết HTTP route/schema (Phase 5).
- Chưa có persistence journal cho command đang chạy (Phase 6).
- Chưa triển khai printer workflow để clear Ticket Pending.
- Chưa xác minh timing delivery bằng thiết bị vật lý.
