# Phase 7 – Automated Testing

## Phạm vi

Phase 7 kiểm tra các tầng LCP, TCP, Simulator, Business Services, HTTP API và Recovery. Có thêm 5 system/end-to-end tests chạy luồng HTTP đến Fake LCR.iQ.

## Cài đặt dependencies phát triển

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

`requirements-dev.txt` cài toàn bộ dependencies runtime và `pytest-cov` để đo coverage.

## Chạy test

Khuyến nghị chạy các nhóm riêng để dễ định vị lỗi và tránh vấn đề treo khi nhiều test tạo TCP server/background recovery thread trong cùng một pytest process.

```powershell
python -m pytest tests/unit -v
python -m pytest tests/integration -v
python -m pytest tests/api -v
python -m pytest tests/system -v
```

Hoặc chạy script:

```powershell
.\scripts\run_tests.ps1
```

Trên Linux/macOS:

```bash
bash scripts/run_tests.sh
```

Script được viết để chạy từng nhóm như một tiến trình pytest riêng và dừng ngay khi nhóm nào fail. Trong lượt Phase 7, script tuần tự vẫn có một lần treo ở nhóm API; do đó không xem toàn bộ script đã được xác minh end-to-end trong môi trường hiện tại.

## Kết quả đã xác minh

| Nhóm | Tests |
|---|---:|
| Unit | 32 PASS |
| Integration | 44 PASS |
| API | 30 PASS |
| System | 5 PASS |
| **Tổng** | **111 PASS** |

Coverage tổng hợp: **86% (2,068/2,406 statements)** cho `lcp/`, `services/`, `api/`, `simulator/`.

- Báo cáo chi tiết: `PHASE7_REPORT.md`
- Test result: `PHASE7_TEST_RESULTS.txt`
- Coverage: `PHASE7_COVERAGE.txt`
- Hướng dẫn học: `docs/PHASE7_WALKTHROUGH.md`

## Regression fix

`simulator/server.py` được cập nhật để shutdown listener trước khi đóng active sessions, đồng bộ `stopping` event với việc đăng ký socket, và chờ single-session lock được giải phóng. Hai test regression mới kiểm tra shutdown và restart.

## Lưu ý

Các kết quả trên được thực thi trên Linux với Python 3.13.5 và Fake LCR.iQ Simulator. Chưa kiểm thử trên Windows hoặc thiết bị LCR.iQ vật lý. Các test không xác nhận hành vi phần cứng thật khi mất điện, printer, van hoặc bơm.

Hai file gốc vẫn nằm trong `legacy/`. Tích hợp và bàn giao entry points mới là Phase 8.
