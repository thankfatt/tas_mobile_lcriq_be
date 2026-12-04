# Python Code Walkthrough – Phase 7: Automated Testing

Tài liệu này giải thích cách kiểm thử project cho người mới học Python, có nền tảng Java/Spring Boot.

## 1. Mục tiêu của testing trong dự án

Một test tự động là đoạn code gọi một thành phần của hệ thống với input đã biết, sau đó so sánh kết quả thực tế với kết quả mong đợi.

So sánh nhanh:

| Python / pytest | Java tương ứng |
|---|---|
| `pytest` | JUnit test runner |
| `def test_xxx():` | `@Test` method |
| `assert actual == expected` | `assertEquals(expected, actual)` |
| `@pytest.fixture` | Test fixture / `@BeforeEach` ở một số trường hợp |
| `yield` trong fixture | Setup rồi teardown bằng `try/finally` |
| `TestClient` | MockMvc / WebTestClient ở tầng HTTP |
| `monkeypatch` / mock | Mockito / test doubles |
| `pytest-cov` | JaCoCo coverage |

## 2. Bốn nhóm kiểm thử

### 2.1 Unit Tests – `tests/unit/`

Kiểm tra một thành phần nhỏ, ví dụ:

- `test_protocol.py`: encode/decode frame, CRC và escaping.
- `test_client.py`: behavior của TCP client khi có response lỗi hoặc timeout.
- `test_models_and_coordinator.py`: model dữ liệu và operation lock.
- `test_recovery_config.py`: validation cấu hình retry.

Unit test cố gắng cô lập logic khỏi thiết bị và mạng thật.

### 2.2 Integration Tests – `tests/integration/`

Kết nối nhiều thành phần thật trong project với Fake LCR.iQ TCP Server:

```text
LCPClient -> TCP socket -> FakeLCRServer -> DeviceState
```

Ví dụ `test_business_services.py` khởi tạo `LCRIntegrationServices`, gọi Start Delivery và sau đó kiểm tra state trong Simulator.

### 2.3 API Tests – `tests/api/`

Dùng FastAPI `TestClient` để gửi HTTP request trực tiếp vào ứng dụng:

```python
response = client.post("/api/connect")
assert response.status_code == 200
```

Đây tương tự cách kiểm thử Spring Controller bằng MockMvc. Request HTTP thực sự đi qua FastAPI router, validation và runtime, còn TCP server phía thiết bị là Simulator.

### 2.4 System / End-to-End Tests – `tests/system/`

`test_end_to_end.py` kết hợp API, services, LCP Client và Fake Device trong một luồng nghiệp vụ.

Ví dụ test workflow:

1. Gọi `POST /api/connect`.
2. Set preset.
3. Start Delivery.
4. Pause Delivery.
5. End Delivery.
6. Đọc ticket và transaction.
7. Acknowledge transaction theo Sale Number.
8. Kiểm tra Ticket Pending vẫn chưa tự bị clear.

Mục tiêu là xác minh các module phối hợp đúng, thay vì chỉ test riêng từng function.

## 3. Đọc một test cụ thể

Ví dụ:

```python
def test_unknown_start_result_is_reconciled_without_duplicate_start(system_environment):
    http, runtime, simulator, state = system_environment
    assert http.post("/api/connect").status_code == 200

    initial_sale_number = state.snapshot()["sale_number"]
    simulator.inject_fault("drop_response", command_id=0x24, command_byte=0x00)

    start = http.post("/api/delivery/start", json={})
    assert start.json()["state"] == "UNKNOWN"
    assert state.snapshot()["delivery_active"] is True
    assert state.snapshot()["sale_number"] == initial_sale_number + 1
```

Giải thích:

- `def`: khai báo function, tương tự method trong Java.
- `system_environment`: fixture được pytest truyền tự động vào test function.
- `http`, `runtime`, `simulator`, `state`: các giá trị được fixture `yield` ra.
- `inject_fault`: yêu cầu Fake Device bỏ response của Start command.
- `assert`: kiểm tra điều kiện phải đúng; nếu sai, test FAIL.
- `UNKNOWN`: backend không thể khẳng định command chưa thực thi, vì response bị mất.

Test không yêu cầu thiết bị thật. Nó xác nhận rằng Simulator đã thực hiện Start trước khi response bị drop, và Backend không phát lại Start.

## 4. Vì sao có `conftest.py`?

`conftest.py` chứa fixture dùng chung cho các test trong cùng thư mục.

Ví dụ `tests/system/conftest.py`:

- Tạo `DeviceState`.
- Khởi động `FakeLCRServer` với port tự chọn (`port=0`).
- Tạo `ApiSettings` trỏ tới server vừa khởi động.
- Tạo `DeviceRuntime` và FastAPI app.
- Dùng `TestClient` để test.
- Sau khi test xong, shutdown runtime và simulator.

Cấu trúc này tương tự test configuration + setup/teardown trong JUnit.

## 5. Regression test cho Simulator shutdown

Phase 7 phát hiện một race condition trong teardown của Fake LCR.iQ. Một connection có thể được accept trong lúc server đang đóng danh sách socket, khiến handler mới giữ single-session guard.

Đã sửa `simulator/server.py` bằng:

- `threading.Event()` tên `stopping` để thông báo server chuẩn bị shutdown.
- Handler kiểm tra event khi chờ `connection_guard`.
- `active_sockets_lock` đảm bảo kiểm tra stopping và đăng ký socket là một thao tác đồng bộ.
- Listener shutdown trước khi chụp/đóng active socket.
- Đợi connection guard được nhả với timeout hữu hạn.

Regression tests trong `test_raw_tcp_stream.py` đảm bảo `stop()` không trả về khi handler còn giữ guard và server có thể start lại sau đó.

## 6. Coverage là gì?

Coverage đo phần trăm câu lệnh được thực thi trong quá trình chạy tests. Coverage cao không chứng minh code không có bug; nó chỉ cho biết nhiều nhánh code đã được test chạy qua.

Project có `requirements-dev.txt` chứa `pytest-cov`.

Các test group được chạy riêng, nhưng dùng `--cov-append` để cộng dồn dữ liệu coverage:

```bash
coverage erase
python -m pytest tests/unit -q --cov=lcp --cov=services --cov=api --cov=simulator --cov-append --cov-report=
python -m pytest tests/integration -q --cov=lcp --cov=services --cov=api --cov=simulator --cov-append --cov-report=
python -m pytest tests/api -q --cov=lcp --cov=services --cov=api --cov=simulator --cov-append --cov-report=
python -m pytest tests/system -q --cov=lcp --cov=services --cov=api --cov=simulator --cov-append --cov-report=
coverage report --include='lcp/*,services/*,api/*,simulator/*' -m
```

Coverage của bản Phase 7 là 86%. Xem `PHASE7_COVERAGE.txt` để biết từng module và các dòng chưa được thực thi.

## 7. Cách chạy test trên Windows

Cài test dependencies:

```powershell
python -m pip install -r requirements-dev.txt
```

Chạy từng nhóm:

```powershell
python -m pytest tests/unit -v
python -m pytest tests/integration -v
python -m pytest tests/api -v
python -m pytest tests/system -v
```

Hoặc:

```powershell
.\scripts\run_tests.ps1
```

Không nên dùng `python -m pytest` toàn project trong cùng một lượt với môi trường hiện tại: đã quan sát thấy lượt chạy monolithic có thể bị treo khi nhiều test TCP/recovery chạy nối tiếp. Runner của project chạy từng nhóm trong tiến trình riêng. Bốn nhóm đã được chạy độc lập và đều PASS.

## 8. Những gì test chưa thể chứng minh

- Không chứng minh firmware/thiết bị thật có phản ứng giống Simulator.
- Không xác minh cơ chế phần cứng khi mất điện.
- Không kiểm tra printer thật hoặc hành vi van/bơm.
- Không thay thế nghiệm thu tại môi trường mạng và thiết bị thật.

Phase 7 là xác minh tự động trong phạm vi code hiện tại. Phase 8 sẽ tích hợp entry points và review cuối, sau đó cần kế hoạch acceptance test trên thiết bị thật trước production.
