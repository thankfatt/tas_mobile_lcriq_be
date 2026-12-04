"""Tuần tự hóa thao tác nghiệp vụ tới cùng một thiết bị LCR.iQ."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator


class DeviceOperationCoordinator:
    """Khóa dùng chung cho các thao tác đơn và thao tác nhiều bước.

    LCPClient đã khóa từng cặp send/receive. Coordinator này khóa toàn bộ một
    nghiệp vụ, ví dụ Set Preset -> Start -> Verify, để polling hoặc command khác
    không chen vào giữa chuỗi thao tác. RLock cho phép service gọi service khác
    trên cùng thread mà không tự deadlock.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._owner_thread_id: int | None = None
        self._current_operation: str | None = None

    @contextmanager
    def operation(self, name: str) -> Iterator[None]:
        """Giữ quyền thao tác thiết bị trong toàn bộ block `with`."""
        with self._lock:
            previous_owner = self._owner_thread_id
            previous_operation = self._current_operation
            self._owner_thread_id = threading.get_ident()
            self._current_operation = name
            try:
                yield
            finally:
                self._owner_thread_id = previous_owner
                self._current_operation = previous_operation

    @property
    def current_operation(self) -> str | None:
        """Tên thao tác đang giữ lock, chủ yếu phục vụ diagnostics/test."""
        return self._current_operation
