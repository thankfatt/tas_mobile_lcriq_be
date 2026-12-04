# Original Python files

Hai file trong thư mục này là bản sao nguyên trạng của source người dùng cung cấp:

- `lcp_console_original.py`
- `lcp_reader_original.py`

Chúng được giữ lại để đối chiếu/học tập, không được import vào Backend mới. Entry point mới ở thư mục gốc là:

- `lcp_console.py`: console diagnostic sử dụng `lcp.client.LCPClient`.
- `lcp_reader.py`: khởi chạy FastAPI thông qua `api.cli.main()`.

Business logic mới nằm trong `services/`, HTTP API nằm trong `api/`, protocol/TCP nằm trong `lcp/`.
