# Phase 7 – Automated Testing & Final Test Review

## 1. Trạng thái

**Phase 7 hoàn thành phần kiểm thử tự động trên Fake LCR.iQ Simulator.**

| Nhóm | Kết quả |
|---|---:|
| Unit | 32 PASS |
| Integration | 44 PASS |
| API | 30 PASS |
| System / End-to-End | 5 PASS |
| **Tổng** | **111 PASS** |

Các nhóm được chạy bằng các tiến trình `pytest` riêng biệt và mỗi nhóm đều hoàn tất PASS. Trong môi trường kiểm thử hiện tại, lượt chạy toàn bộ test trong một tiến trình bị treo sau khoảng 60 test. Một lần chạy runner Bash theo nhóm cũng treo khi bắt đầu nhóm API sau khi unit và integration đã PASS, mặc dù nhóm API chạy độc lập hoàn tất 30/30. Vì vậy **111 PASS là kết quả của bốn lượt chạy nhóm riêng biệt**, không phải một lượt pytest monolithic hay một lần chạy script end-to-end thành công. Script PowerShell/Bash đã được tạo để tiện chạy lại; chưa thể xác nhận runner chạy xuyên suốt ổn định trong môi trường hiện tại.

## 2. Phạm vi Phase 7

### 2.1. Test hiện có được rà soát và chạy lại

- LCP protocol encoding/decoding, CRC, escaping và frame parsing.
- TCP connection lifecycle, timeout và partial read.
- LCP response validation, Message Identifier và response status.
- Device, Delivery, Transaction và Ticket business services.
- Fault injection: dropped response, reset, CRC sai, sai address/sequence, BUSY, delayed request và Not Supported.
- API schema validation, HTTP error contract, compatibility aliases và OpenAPI routes.
- Recovery sau device restart/application restart, retry/backoff, UNKNOWN command và stale snapshot.

### 2.2. Kiểm thử mới được bổ sung

`tests/system/test_end_to_end.py` bổ sung 5 kiểm thử xuyên suốt:

1. HTTP → FastAPI → Business Services → LCP Client → Fake LCR.iQ: preset, start, pause, end, ticket, transaction read và acknowledge.
2. Start thực thi trên Simulator nhưng response bị drop: API trả UNKNOWN; sau reconnect chỉ reconcile, không phát lại Start.
3. Các HTTP alias cũ (`/api/data`, `/api/start`, `/api/stop`, `/api/end`, GET connect/disconnect) còn hoạt động.
4. Nhiều HTTP read request đồng thời không làm hỏng LCP session.
5. OpenAPI schema chứa các endpoint và request models cốt lõi.

### 2.3. Regression fix trong Simulator

Rà soát full-suite cho thấy lifecycle của Fake LCR.iQ TCP server có một race khi shutdown: listener có thể accept một connection mới trong lúc code đang chụp danh sách socket để đóng. Handler mới có thể giữ single-session guard sau teardown.

Đã cập nhật `simulator/server.py`:

- Thêm `stopping` event cho TCP server.
- Handler đang chờ single-session guard kiểm tra cờ dừng và thoát có giới hạn.
- Đăng ký active socket dưới lock, đồng bộ với thao tác shutdown.
- Dừng listener trước khi chụp và đóng active sockets.
- Chờ connection guard được nhả trước khi `stop()` / `crash()` trả về, với timeout hữu hạn.

Bổ sung 2 regression tests ở `tests/integration/test_raw_tcp_stream.py`:

- Shutdown khi còn active TCP client phải giải phóng connection guard.
- Simulator có thể start lại và tiếp nhận LCP synchronization sau shutdown.

## 3. Coverage

Coverage được thu bằng `pytest-cov` qua bốn nhóm chạy riêng, sau đó append vào cùng file coverage.

**Tổng line coverage: 86% (2,068 / 2,406 statements).**

| Module | Coverage |
|---|---:|
| `api/app.py` | 91% |
| `api/runtime.py` | 83% |
| `api/schemas.py` | 94% |
| `lcp/client.py` | 84% |
| `lcp/protocol.py` | 90% |
| `lcp/stream_parser.py` | 96% |
| `services/delivery_service.py` | 76% |
| `services/device_service.py` | 89% |
| `services/transaction_service.py` | 88% |
| `services/coordinator.py` | 96% |
| `simulator/server.py` | 79% |
| `simulator/state.py` | 89% |

Chi tiết từng dòng chưa được cover nằm trong `PHASE7_COVERAGE.txt`. Coverage không thay thế cho kiểm thử thiết bị thật và không tự chứng minh tính đúng đắn của hành vi phần cứng.

## 4. Lệnh chạy

Cài dependencies phát triển:

```bash
python -m pip install -r requirements-dev.txt
```

Chạy từng nhóm:

```bash
python -m pytest tests/unit -v
python -m pytest tests/integration -v
python -m pytest tests/api -v
python -m pytest tests/system -v
```

Windows PowerShell:

```powershell
.\scripts\run_tests.ps1
```

Linux/macOS:

```bash
bash scripts/run_tests.sh
```

Coverage (chạy từng nhóm, giữ kết quả coverage trước đó):

```bash
coverage erase
python -m pytest tests/unit -q --cov=lcp --cov=services --cov=api --cov=simulator --cov-append --cov-report=
python -m pytest tests/integration -q --cov=lcp --cov=services --cov=api --cov=simulator --cov-append --cov-report=
python -m pytest tests/api -q --cov=lcp --cov=services --cov=api --cov=simulator --cov-append --cov-report=
python -m pytest tests/system -q --cov=lcp --cov=services --cov=api --cov=simulator --cov-append --cov-report=
coverage report --include='lcp/*,services/*,api/*,simulator/*' -m
```

## 5. Môi trường và giới hạn kiểm thử

- Python 3.13.5.
- pytest 9.0.2.
- pytest-cov 7.0.0 / coverage 7.13.3.
- FastAPI TestClient và Fake LCR.iQ TCP/LCP Simulator.
- Môi trường thực thi: Linux.

Chưa kiểm thử trên Windows trực tiếp; script PowerShell được tạo nhưng chưa chạy trong môi trường Windows. Chưa kết nối hoặc nghiệm thu với LCR.iQ vật lý.

Các test không thể xác minh:

- Firmware LCR.iQ thật có cùng hành vi/timing với Simulator hay không.
- Hành vi van, bơm, relay hoặc cơ chế an toàn vật lý khi mất điện.
- Printer thực tế và quy trình in/clear ticket trên thiết bị thật.
- Độ bền khi chạy tải cao dài hạn trên mạng công nghiệp.

## 6. Tình trạng source và hai file gốc

- `legacy/lcp_console_original.py` và `legacy/lcp_reader_original.py` vẫn được bảo toàn.
- Phase 7 không thay thế hai file này.
- Việc tích hợp entry point cuối cùng và bàn giao `lcp_console.py` / `lcp_reader.py` bản mới thuộc Phase 8.

## 7. Kết luận

Phase 7 đã có 111 test PASS theo bốn nhóm độc lập, 86% line coverage cho các module LCP/Services/API/Simulator, và bổ sung end-to-end/regression tests. Đây là cơ sở để chuyển sang Phase 8 – Final Integration & Review, nhưng không phải xác nhận production-readiness hoặc nghiệm thu thiết bị vật lý.
