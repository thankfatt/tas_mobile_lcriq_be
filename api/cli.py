"""Command-line entry point để chạy HTTP API bằng Uvicorn."""

from __future__ import annotations

import argparse
import os
from typing import Sequence

import uvicorn

from .config import ApiSettings


def build_parser() -> argparse.ArgumentParser:
    """Tạo parser cho các tùy chọn chạy API.

    Các giá trị không truyền qua command line sẽ lấy từ file .env hoặc
    environment variables. Việc bind API mặc định vào localhost giúp tránh
    vô tình mở một API điều khiển thiết bị ra toàn mạng.
    """
    parser = argparse.ArgumentParser(
        prog="lcp_reader",
        description="Khởi chạy LCR.iQ Integration REST API.",
    )
    parser.add_argument("--host", help="Địa chỉ bind HTTP API (mặc định từ API_HOST).")
    parser.add_argument("--port", type=int, help="Cổng HTTP API (mặc định từ API_PORT).")
    parser.add_argument("--lcr-host", help="IP/hostname của thiết bị LCR.iQ.")
    parser.add_argument("--lcr-port", type=int, help="TCP port của thiết bị LCR.iQ.")
    parser.add_argument("--to-node", type=int, help="LCP destination node, mặc định 250.")
    parser.add_argument("--from-node", type=int, help="LCP host node, mặc định 254.")
    parser.add_argument(
        "--reload",
        action="store_true",
        help="Bật Uvicorn auto-reload chỉ dành cho phát triển local.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Khởi chạy Uvicorn sau khi áp dụng các tham số ghi đè.

    Args:
        argv: Danh sách argument; None nghĩa là đọc sys.argv.

    Side effects:
        Cập nhật environment variables cho process hiện tại và chạy HTTP server.
    """
    args = build_parser().parse_args(argv)
    overrides = {
        "API_HOST": args.host,
        "API_PORT": args.port,
        "LCR_HOST": args.lcr_host,
        "LCR_PORT": args.lcr_port,
        "LCR_TO_NODE": args.to_node,
        "LCR_FROM_NODE": args.from_node,
    }
    for key, value in overrides.items():
        if value is not None:
            os.environ[key] = str(value)

    settings = ApiSettings.from_env()
    print("[*] LCR.iQ Integration API")
    print(f"[*] HTTP: http://{settings.api_host}:{settings.api_port}")
    print(f"[*] Swagger: http://{settings.api_host}:{settings.api_port}/docs")
    print(f"[*] Device: {settings.device_host}:{settings.device_port}")
    print(f"[*] LCP Nodes: to={settings.to_node}, from={settings.from_node}")
    print("[*] API binds localhost by default; LAN exposure requires explicit API_HOST.")

    if args.reload:
        # Reload starts a fresh worker process that imports api.app after the
        # environment overrides above, so the import string is safe here.
        uvicorn.run("api.app:app", host=settings.api_host, port=settings.api_port, reload=True)
        return
    # ``python -m api`` imports the api package (and its module-level app)
    # before these overrides are applied, so that app still holds the .env/
    # default device. Build the served app from the resolved settings instead,
    # otherwise --lcr-host/--lcr-port would be printed but silently ignored.
    from .app import create_app

    uvicorn.run(create_app(settings=settings), host=settings.api_host, port=settings.api_port)
