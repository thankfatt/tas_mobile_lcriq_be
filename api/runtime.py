"""Request-scoped TCP/LCP sessions and cached, non-connected API state."""

from __future__ import annotations

import copy
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from lcp.exceptions import CommandNotSupportedError
from lcp.client import LCPClient
from services.exceptions import DeviceAccessTimeoutError
from services.integration import LCRIntegrationServices

from .config import ApiSettings
from .readable import readable_data
from .serialization import to_primitive


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DeviceRuntime:
    """Serialize access to one physical device and never retain its socket.

    A fresh client/service pair exists only inside ``device_session``. The
    runtime retains the most recent decoded snapshot for legacy cache routes,
    but never the client, service, TCP socket, or a background worker.
    """

    def __init__(self, settings: ApiSettings) -> None:
        self.settings = settings
        self._device_access_lock = threading.Lock()
        self._state_lock = threading.RLock()
        self._state: dict[str, Any] = {
            "connection_state": "DISCONNECTED",
            "connected": False,
            "desired_connected": False,
            "last_updated": None,
            "error": None,
            "data_quality": "UNKNOWN",
            "device": None,
            "device_id": None,
            "measurements": None,
            "readable": None,
            "diagnostics": [],
            "stale": True,
            "reconnect_attempts": 0,
            "next_retry_in_seconds": None,
            "last_recovery_at": None,
            "recovery": None,
            "command_outcome_unknown": False,
            "recovery_required": False,
        }

    def startup(self) -> None:
        """No device connection is opened at API startup."""

    def shutdown(self) -> None:
        """No persistent connection or worker exists to stop."""

    @contextmanager
    def device_session(self) -> Iterator[LCRIntegrationServices]:
        """Acquire the device, connect/synchronize, yield, then always close.

        The bounded lock wait prevents concurrent HTTP requests from opening
        competing LCP sessions in this API process.
        """
        from lcp.client import LCPClient

        acquired = self._device_access_lock.acquire(
            timeout=self.settings.device_access_timeout_seconds
        )
        if not acquired:
            raise DeviceAccessTimeoutError(
                "Hết thời gian chờ lượt truy cập thiết bị; một request khác đang sử dụng LCR.iQ"
            )

        try:
            client = LCPClient(
                self.settings.device_host,
                self.settings.device_port,
                to_node=self.settings.to_node,
                from_node=self.settings.from_node,
                connect_timeout=self.settings.connect_timeout,
                read_timeout=self.settings.read_timeout,
            )
            services = LCRIntegrationServices(client)
            self._set_connection_state("CONNECTING", error=None)
            services.connect()
            self._set_connection_state("CONNECTED", error=None, connected=True)
            yield services
        except Exception as exc:
            self._set_connection_state("ERROR", error=f"{type(exc).__name__}: {exc}")
            raise
        finally:
            try:
                if "services" in locals():
                    services.disconnect()
            finally:
                self._set_connection_state("DISCONNECTED", connected=False)
                self._device_access_lock.release()

    def connect(self) -> dict[str, Any]:
        """Compatibility operation: perform one snapshot read, then close."""
        return self.refresh_snapshot_once()

    def disconnect(self) -> dict[str, Any]:
        """Compatibility operation: there is no persistent session to close."""
        self._set_connection_state("DISCONNECTED", connected=False)
        return self.get_status()

    def refresh_snapshot(self) -> dict[str, Any]:
        """Compatibility alias for a request-scoped snapshot read."""
        return self.refresh_snapshot_once()

    def refresh_snapshot_once(self) -> dict[str, Any]:
        with self.device_session() as services:
            snapshot = self.collect_dashboard_snapshot(services)
            self._publish_snapshot(snapshot)
        result = self.get_status()
        result["session_closed"] = True
        return result

    def collect_dashboard_snapshot(self, services: LCRIntegrationServices) -> dict[str, Any]:
        """Read dashboard data using the caller's already-open session."""
        diagnostic_start = services.client.exchange_sequence
        identity = services.device.get_product_identity()
        version = services.device.get_version()
        try:
            machine_status = services.device.get_machine_status()
            machine_status_warning = None
        except CommandNotSupportedError as exc:
            machine_status = None
            machine_status_warning = str(exc)
        measurements = services.device.get_measurements()
        delivery_status = measurements.get("delivery_status")
        warnings = list(measurements.get("measurement_warnings", []))
        if machine_status_warning:
            warnings.append({"code": "MACHINE_STATUS_UNSUPPORTED", "message": machine_status_warning})
        return {
            "identity": identity,
            "firmware": version,
            "machine_status": machine_status,
            "measurements": measurements,
            "delivery_status": delivery_status,
            "warnings": warnings,
            "diagnostics": services.client.get_exchanges(diagnostic_start),
        }

    def get_status(self) -> dict[str, Any]:
        with self._state_lock:
            result = copy.deepcopy(self._state)
        updated_at = result.get("last_updated")
        stale = True
        if updated_at:
            try:
                updated = datetime.fromisoformat(updated_at)
                stale = (datetime.now(timezone.utc) - updated).total_seconds() > self.settings.stale_after_seconds
            except (TypeError, ValueError):
                stale = True
        result["desired_connected"] = False
        result["stale"] = stale
        return result

    @property
    def device_id(self) -> str | None:
        with self._state_lock:
            return self._state["device_id"]

    def set_device_id(self, device_id: str | None) -> None:
        with self._state_lock:
            self._state["device_id"] = device_id

    def mark_command_outcome_unknown(self, message: str) -> None:
        """Record uncertainty; never retry the business command automatically."""
        with self._state_lock:
            self._state.update({
                "command_outcome_unknown": True,
                "recovery_required": True,
                "connection_state": "DISCONNECTED",
                "connected": False,
                "desired_connected": False,
                "error": message,
                "stale": True,
            })

    def _publish_snapshot(self, snapshot: dict[str, Any]) -> None:
        measurements = to_primitive(snapshot["measurements"])
        delivery = to_primitive(snapshot.get("delivery_status"))
        if isinstance(delivery, dict):
            delivery["status_word"] = delivery.get("delivery_status")
            delivery["code_word"] = delivery.get("delivery_code")
        device = {
            "identity": to_primitive(snapshot["identity"]),
            "version": to_primitive(snapshot["firmware"]),
            "machine_status": to_primitive(snapshot["machine_status"]),
            "flow_rate": measurements.get("flow_rate"),
            "gross_volume": measurements.get("gross_volume"),
            "net_volume": measurements.get("net_volume"),
            "temperature": measurements.get("temperature"),
            "delivery_status": delivery,
            "recent_transactions": [],
            "last_transaction": None,
        }
        readable = {
            "identity": readable_data(to_primitive(snapshot["identity"])),
            "firmware": readable_data(to_primitive(snapshot["firmware"])),
            "machine_status": readable_data(to_primitive(snapshot["machine_status"])),
            "measurements": readable_data(measurements),
        }
        with self._state_lock:
            self._state.update({
                "last_updated": _utc_now(),
                "error": None,
                "data_quality": "PARTIAL" if snapshot.get("warnings") else "COMPLETE",
                "device": device,
                "measurements": measurements,
                "readable": readable,
                "diagnostics": snapshot.get("diagnostics", []),
                "warnings": snapshot.get("warnings", []),
                "stale": False,
            })

    def _set_connection_state(self, state: str, *, error: str | None = None, connected: bool = False) -> None:
        with self._state_lock:
            self._state.update({
                "connection_state": state,
                "connected": connected,
                "desired_connected": False,
                "error": error,
            })
