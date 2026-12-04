"""SQLite persistence for API and device-interaction logs."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LogStore:
    def __init__(self, database_path: str) -> None:
        if not database_path:
            raise ValueError("database_path không được để trống")
        self.database_path = Path(database_path)

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path, timeout=5)
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS system_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT,
                    logged_at TEXT NOT NULL,
                    level TEXT NOT NULL,
                    source TEXT NOT NULL,
                    message TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS device_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    logged_at TEXT NOT NULL,
                    action TEXT NOT NULL,
                    result TEXT NOT NULL,
                    details TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_system_logs_device "
                "ON system_logs(device_id, id DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_device_logs_device "
                "ON device_logs(device_id, id DESC)"
            )
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def record_system_log(
        self,
        *,
        device_id: str | None,
        level: str,
        source: str,
        message: str,
    ) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO system_logs(device_id, logged_at, level, source, message)
                VALUES (?, ?, ?, ?, ?)
                """,
                (device_id, _utc_now(), level, source, message),
            )

    def record_device_log(
        self,
        *,
        device_id: str,
        action: str,
        result: str,
        details: str,
    ) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO device_logs(device_id, logged_at, action, result, details)
                VALUES (?, ?, ?, ?, ?)
                """,
                (device_id, _utc_now(), action, result, details),
            )

    def read_system_logs(
        self, device_id: str, *, limit: int, offset: int
    ) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT id, device_id, logged_at, level, source, message
                FROM system_logs
                WHERE device_id = ?
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (device_id, limit, offset),
            ).fetchall()
        return [
            {
                "id": row[0],
                "device_id": row[1],
                "logged_at": row[2],
                "level": row[3],
                "source": row[4],
                "message": row[5],
            }
            for row in rows
        ]

    def read_device_logs(
        self, device_id: str, *, limit: int, offset: int
    ) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT id, device_id, logged_at, action, result, details
                FROM device_logs
                WHERE device_id = ?
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (device_id, limit, offset),
            ).fetchall()
        return [
            {
                "id": row[0],
                "device_id": row[1],
                "logged_at": row[2],
                "action": row[3],
                "result": row[4],
                "details": row[5],
            }
            for row in rows
        ]
