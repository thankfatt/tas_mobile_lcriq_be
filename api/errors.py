"""Shared JSON error envelope for API routes and controllers."""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse


def error_response(code: str, message: str, status_code: int, details: Any = None) -> JSONResponse:
    payload: dict[str, Any] = {"success": False, "error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details
    # Additive metadata: handlers return only after request-scoped session
    # cleanup (or before opening one), so no device socket remains held.
    payload["meta"] = {"data_quality": "ERROR", "session_closed": True}
    return JSONResponse(status_code=status_code, content=payload)
