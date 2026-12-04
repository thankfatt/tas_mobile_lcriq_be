"""Entry point chính của Python Backend LCR.iQ.

File này thay thế vai trò chạy server của lcp_reader.py cũ. Business logic đã
được tách vào api/, services/ và lcp/. Bản source cũ được lưu trong legacy/.

Chạy:
    python lcp_reader.py
    python lcp_reader.py --lcr-host 127.0.0.1 --lcr-port 10000
    python lcp_reader.py --host 0.0.0.0 --port 5000  # chỉ khi cần mở trong LAN
"""

from api.cli import main


if __name__ == "__main__":
    main()
