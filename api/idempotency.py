"""Persistent idempotency keys for state-changing delivery commands."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


_RETENTION = timedelta(hours=24)


class IdempotencyConflictError(Exception):
    """A command ID was reused for a different device, operation, or payload."""


@dataclass(frozen=True, slots=True)
class CommandClaim:
    claimed: bool
    status: str
    response: dict[str, Any] | None = None


class CommandIdempotencyStore:
    def __init__(self, database_path: str) -> None:
        if not database_path:
            raise ValueError("database_path không được để trống")
        self.database_path = Path(database_path)

    def _connect(self) -> sqlite3.Connection:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path, timeout=5)
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS command_idempotency (
                command_id TEXT PRIMARY KEY,
                device_id TEXT NOT NULL,
                operation TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                status TEXT NOT NULL,
                response_json TEXT
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_command_idempotency_expiry "
            "ON command_idempotency(expires_at)"
        )
        return connection

    def claim(
        self,
        command_id: str,
        device_id: str,
        operation: str,
        payload: dict[str, Any],
    ) -> CommandClaim:
        now = datetime.now(timezone.utc)
        now_text = now.isoformat()
        expires_text = (now + _RETENTION).isoformat()
        request_hash = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
        ).hexdigest()

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DELETE FROM command_idempotency WHERE expires_at <= ?",
                (now_text,),
            )
            row = connection.execute(
                """
                SELECT device_id, operation, request_hash, status, response_json
                FROM command_idempotency
                WHERE command_id = ?
                """,
                (command_id,),
            ).fetchone()
            if row is not None:
                if row[0] != device_id or row[1] != operation or row[2] != request_hash:
                    raise IdempotencyConflictError(
                        "command_id đã được dùng cho thiết bị hoặc nội dung lệnh khác"
                    )
                response = json.loads(row[4]) if row[4] else None
                connection.commit()
                return CommandClaim(False, row[3], response)

            connection.execute(
                """
                INSERT INTO command_idempotency (
                    command_id, device_id, operation, request_hash,
                    created_at, expires_at, status, response_json
                ) VALUES (?, ?, ?, ?, ?, ?, 'PENDING', NULL)
                """,
                (
                    command_id,
                    device_id,
                    operation,
                    request_hash,
                    now_text,
                    expires_text,
                ),
            )
            connection.commit()
            return CommandClaim(True, "PENDING")
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def complete(
        self,
        command_id: str,
        *,
        status: str,
        response: dict[str, Any],
    ) -> None:
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                UPDATE command_idempotency
                SET status = ?, response_json = ?
                WHERE command_id = ?
                """,
                (status, json.dumps(response, sort_keys=True, default=str), command_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"Không tìm thấy command_id để cập nhật: {command_id}")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
