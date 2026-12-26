"""Cấu hình tập trung HTTP API và thiết bị từ environment variables."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field

from dotenv import load_dotenv

# Nạp .env khi chạy local; biến môi trường của hệ thống vẫn được ưu tiên.
load_dotenv()


@dataclass(frozen=True, slots=True)
class ApiSettings:
    """Cấu hình tập trung cho HTTP API và các phiên TCP/LCP theo request."""

    device_host: str = "192.168.1.100"
    device_port: int = 10000
    to_node: int = 250
    from_node: int = 254
    connect_timeout: float = 5.0
    read_timeout: float = 10.0
    device_access_timeout_seconds: float = 10.0
    api_host: str = "127.0.0.1"
    api_port: int = 5001
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )
    stale_after_seconds: float = 5.0
    enable_transaction_record_read: bool = False
    jwt_secret_key: str = field(default_factory=lambda: secrets.token_urlsafe(48))
    jwt_access_token_minutes: int = 60

    @classmethod
    def from_env(cls) -> "ApiSettings":
        """Đọc cấu hình từ biến môi trường LCR_* và API_*.

        Ví dụ:
            LCR_HOST=192.168.1.100
            LCR_PORT=10000
        """
        origins = os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        )
        return cls(
            device_host=os.getenv("LCR_HOST", "192.168.1.100"),
            device_port=int(os.getenv("LCR_PORT", "10000")),
            to_node=int(os.getenv("LCR_TO_NODE", "250")),
            from_node=int(os.getenv("LCR_FROM_NODE", "254")),
            connect_timeout=float(os.getenv("LCR_CONNECT_TIMEOUT", "5.0")),
            read_timeout=float(os.getenv("LCR_READ_TIMEOUT", "10.0")),
            device_access_timeout_seconds=float(os.getenv("LCR_DEVICE_ACCESS_TIMEOUT_SECONDS", "10.0")),
            api_host=os.getenv("API_HOST", "127.0.0.1"),
            api_port=int(os.getenv("API_PORT", "5001")),
            cors_origins=tuple(item.strip() for item in origins.split(",") if item.strip()),
            stale_after_seconds=float(os.getenv("STALE_AFTER_SECONDS", "5.0")),
            enable_transaction_record_read=os.getenv("LCR_ENABLE_TRANSACTION_RECORD_READ", "false").strip().lower() in {"1", "true", "yes", "on"},
            jwt_secret_key=(os.getenv("JWT_SECRET_KEY") if os.getenv("JWT_SECRET_KEY", "").strip() and not os.getenv("JWT_SECRET_KEY", "").startswith("CHANGE_") else secrets.token_urlsafe(48)),
            jwt_access_token_minutes=int(os.getenv("JWT_ACCESS_TOKEN_MINUTES", "60")),
        )

    def __post_init__(self) -> None:
        if not self.device_host:
            raise ValueError("device_host không được để trống")
        if not 1 <= self.device_port <= 65535:
            raise ValueError("device_port phải nằm trong khoảng 1..65535")
        if not 0 <= self.to_node <= 255 or not 1 <= self.from_node <= 255:
            raise ValueError("Địa chỉ LCP node không hợp lệ")
        if self.connect_timeout <= 0 or self.read_timeout <= 0 or self.device_access_timeout_seconds <= 0:
            raise ValueError("TCP và device access timeout phải lớn hơn 0")
        if not 1 <= self.api_port <= 65535:
            raise ValueError("api_port phải nằm trong khoảng 1..65535")
        if self.stale_after_seconds <= 0:
            raise ValueError("stale threshold phải dương")
        if self.jwt_access_token_minutes <= 0:
            raise ValueError("JWT_ACCESS_TOKEN_MINUTES phải dương")
