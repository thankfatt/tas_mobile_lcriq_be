# LCR.iQ Integration System – Final Integrated Project (Phase 8)

Project Python tích hợp Java Backend và Flutter với thiết bị LCR.iQ qua TCP/IP + LCP. FastAPI là lớp HTTP duy nhất giao tiếp với thiết bị. Automated tests dùng mock; real-device test không chạy tự động.

## 1. Kiến trúc

```text
ReactJS Frontend
      | HTTP / JSON
      v
lcp_reader.py  ->  FastAPI (api/)
                       |
                       v
                  DeviceRuntime
                       |
          +------------+-------------+
          |            |             |
          v            v             v
      Device       Delivery      Transaction
      Service       Service        Service
          \            |             /
           +-----------+------------+
                       |
                 LCPClient (lcp/)
                       |
                  TCP / LCP
                       |
                  LCR.iQ Device

lcp_console.py: diagnostic console riêng, không nằm trong HTTP business flow.
```

## 2. Cấu trúc thư mục

- `lcp/`: LCP frame, CRC, escaping, stream parser, TCP client và exceptions.
- `services/`: Device, Delivery, Transaction/Ticket services và operation coordinator.
- `api/`: FastAPI routes, schemas, runtime và request-scoped device sessions.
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

Mỗi request cần dữ liệu thiết bị sẽ tự mở một session TCP/LCP, đọc dữ liệu rồi đóng session. Không có auto polling, monitoring worker hoặc reconnect worker. Dashboard dùng `GET /api/v1/device/snapshot` khi người dùng bấm Refresh. Khóa điều phối là process-local; chạy một Uvicorn worker cho mỗi thiết bị.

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

CLI đưa các tham số vào `ApiSettings`; runtime truyền chúng trực tiếp cho `LCPClient`. API mặc định bind `127.0.0.1`. Để điện thoại Android thật truy cập qua Wi-Fi, chỉ trên mạng riêng tin cậy, có thể bind `--host 0.0.0.0` rồi giới hạn inbound TCP port 5001 bằng Windows Firewall; app phải nhập IPv4 LAN của máy tính. API chưa có authentication, không mở ra Internet/mạng công cộng. Nếu điện thoại nối USB và bật USB debugging, có thể dùng `adb reverse tcp:5001 tcp:5001` và giữ API bind `127.0.0.1`. Dùng port `10000` cho LCR.iQ thật theo cấu hình hiện hành; không tự đổi IP, port hay node address.

## 8. REST API cốt lõi

| Method | Endpoint | Mục đích |
|---|---|---|
| GET | `/health` | Health check API |
| GET | `/api/status` | Snapshot và connection state |
| GET | `/api/connection` | Trạng thái kết nối |
| GET | `/api/v1/device/snapshot` | Đọc dashboard trong một session, trả JSON `data` + `meta`, đóng session trước khi trả |
| POST | `/api/connect` | Alias tương thích: đọc snapshot một lần rồi đóng session |
| POST | `/api/disconnect` | Alias tương thích; không có session nền để giữ |
| POST | `/api/monitor/refresh` | Manual refresh: mở session, đọc snapshot, đóng session |
| GET | `/api/device/identity` | Product ID và product name |
| GET | `/api/device/version` | Firmware version |
| GET | `/api/device/security-level` | Security Level |
| GET | `/api/device/status` | Machine status |
| GET | `/api/v1/device/status` | Read documented machine/delivery state and status/error flags in one session |
| GET | `/api/device/measurements` | Measurement fields |
| GET | `/api/v1/device/dashboard` | Read mobile measurements, delivery details/status, and last-delivery fields in one device session |
| GET | `/api/device/field-parameters` | Discover LCR.iQ field type/width/security metadata via read-only `0x7A` (firmware support required) |
| GET | `/api/delivery/status` | Delivery status/code |
| POST | `/api/delivery/preset` | Set preset |
| POST | `/api/delivery/start` | Start delivery |
| POST | `/api/delivery/stop` | Pause/Stop delivery |
| POST | `/api/delivery/end` | End delivery |
| GET | `/api/transactions` | Đọc transaction cũ nhất, không xóa |
| GET | `/api/v1/transactions/oldest` | Đọc tối đa một transaction cũ nhất; mặc định bị tắt bởi `LCR_ENABLE_TRANSACTION_RECORD_READ=false` |
| POST | `/api/transactions/acknowledge` | Xác nhận và xóa transaction cũ nhất |
| GET | `/api/transactions/last-delivery` | Chi tiết delivery cuối |
| GET | `/api/ticket` | Đọc các dòng ticket |

Các alias tương thích từ source cũ được giữ: `GET /api/data`, `GET /api/connect`, `GET /api/disconnect`, `POST /api/start`, `POST /api/stop`, `POST /api/end`. GET connect/disconnect chỉ giữ để hỗ trợ frontend cũ; code frontend mới nên dùng POST.

`GET /api/v1/device/dashboard` reads current temperature and measurement fields,
the delivery state and preset, and documented last-delivery fields without
reading or acknowledging transaction record `0x2A`. Field 100 is the documented
gross totalizer at delivery start; Field 17 is returned only as a cumulative
totalizer and is explicitly not claimed to be the last delivery's end reading.
Field 126 average flow is returned with its Field 128 raw base, but its time
unit remains UNKNOWN because the List 54 mapping is unresolved. Fields 0/1/11
describe the active product; LCP Revision L does not confirm a historical
Product Name field for LCR.iQ, so `product_name` remains UNKNOWN.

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

Các API điều khiển mở session riêng nhưng không được gọi trên thiết bị thật trong giai đoạn kiểm thử chỉ đọc. Preset value được scale theo Field 39; cần xác nhận đơn vị payload với frontend trước khi vận hành.

Đọc transaction không xóa dữ liệu. Muốn acknowledge, gọi POST `/api/transactions/acknowledge` với `expected_sale_number` và `confirm: true`. `GET /api/transactions?delete=true` bị từ chối có chủ đích.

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

## 12. Tài liệu học bằng tiếng Việt

Đọc theo thứ tự:

1. `docs/PHASE2_WALKTHROUGH.md` – LCP protocol và TCP Client.
2. `docs/PHASE3_WALKTHROUGH.md` – tài liệu lịch sử về protocol test harness (không còn được phân phối/chạy trong cấu hình hiện tại).
3. `docs/PHASE4_WALKTHROUGH.md` – Business Services.
4. `docs/PHASE5_WALKTHROUGH.md` – FastAPI.
5. `docs/PHASE6_WALKTHROUGH.md` – Recovery.
6. `docs/PHASE7_WALKTHROUGH.md` – Automated Testing.
7. `docs/PHASE8_WALKTHROUGH.md` – hai entry point và cách vận hành project cuối.
8. `docs/SCREEN_FIELD_MAPPING.md` – mapping màn hình vật lý sang LCP field/API và trạng thái xác minh.
9. `API_CONTRACT.md` và `API_RESPONSE_STANDARD.md` – contract snapshot và response.

Báo cáo Final Integration: `PHASE8_REPORT.md`. Kết quả test: `PHASE8_TEST_RESULTS.txt`.

## 13. Giới hạn và xác minh trước production

- Kết nối TCP tới `192.168.1.100:10000` chưa thành công từ môi trường Codex; xem `REAL_DEVICE_TEST_REPORT.md`.
- Chưa xác minh firmware/field behavior và timing trên đúng thiết bị triển khai.
- Chưa nghiệm thu printer, van, bơm, relay hoặc hành vi vật lý khi mất điện.
- Chưa có Authentication/Authorization; cần bổ sung trước khi expose API ra mạng không tin cậy.
- Cần frontend source để nghiệm thu trực tiếp toàn bộ request/response contract và đơn vị preset.
- Không tự động retry command có kết quả UNKNOWN; người vận hành cần đọc lại trạng thái trước khi quyết định.
