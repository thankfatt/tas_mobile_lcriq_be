"""Documented read-only LCR.iQ machine and delivery status decoding."""

from __future__ import annotations

from typing import Any

from .constants import (
    DEL_CODE_BEGIN_DELIVERY, DEL_CODE_CALIBRATION_EVENT,
    DEL_CODE_CONFIGURATION_EVENT, DEL_CODE_DELIVERY_ACTIVE,
    DEL_CODE_FLOW_ACTIVE, DEL_CODE_NEW_DELIVERY_QUEUED,
    DEL_STATUS_COMPENSATION_SETUP_ERROR, DEL_STATUS_CRITICAL_DATA_ACCESS_ERROR,
    DEL_STATUS_END_REQUEST, DEL_STATUS_LAP_PAD_DISCONNECTED,
    DEL_STATUS_METER_CALIBRATION_ERROR, DEL_STATUS_NO_FLOW,
    DEL_STATUS_POWER_FAILURE_OVER_15_SECONDS, DEL_STATUS_PRESET_FIELD_ERROR,
    DEL_STATUS_PRESET_REACHED, DEL_STATUS_PRINTER_OFFLINE_OR_BUSY,
    DEL_STATUS_PROGRAM_CHECKSUM_ERROR, DEL_STATUS_PULSER_REVERSALS,
    DEL_STATUS_STOP_REQUEST, DEL_STATUS_TEMPERATURE_HARDWARE_ERROR,
    DEL_STATUS_TEMPERATURE_OUT_OF_RANGE, DEL_STATUS_WATCHDOG_RESET,
)
from .models import MachineStatus


REGISTER_STATES = {
    0x00: "RUN_STATE",
    0x10: "STOP_STATE",
    0x20: "IDLE_END_DELIVERY_STATE",
    0x30: "AUXILIARY_STATE",
    0x40: "SHIFT_STATE",
    0x50: "CALIBRATE_STATE",
    0x60: "WAIT_FOR_NO_FLOW_STATE",
}
SWITCH_POSITIONS = {
    0: "BETWEEN_POSITIONS", 1: "RUN", 2: "STOP", 3: "PRINT",
    4: "SHIFT_PRINT", 5: "CALIBRATE",
}

_STATUS_FLAGS = {
    DEL_STATUS_PROGRAM_CHECKSUM_ERROR: "program_checksum_error",
    DEL_STATUS_TEMPERATURE_HARDWARE_ERROR: "temperature_hardware_error",
    DEL_STATUS_WATCHDOG_RESET: "watchdog_reset",
    DEL_STATUS_COMPENSATION_SETUP_ERROR: "compensation_setup_error",
    DEL_STATUS_TEMPERATURE_OUT_OF_RANGE: "temperature_out_of_range",
    DEL_STATUS_METER_CALIBRATION_ERROR: "meter_calibration_error",
    DEL_STATUS_PULSER_REVERSALS: "pulser_reversals_error",
    DEL_STATUS_PRESET_REACHED: "preset_reached",
    DEL_STATUS_NO_FLOW: "no_flow_stop",
    DEL_STATUS_STOP_REQUEST: "stop_request",
    DEL_STATUS_END_REQUEST: "end_request",
    DEL_STATUS_POWER_FAILURE_OVER_15_SECONDS: "power_failure_over_15_seconds",
    DEL_STATUS_PRESET_FIELD_ERROR: "preset_field_error",
    DEL_STATUS_LAP_PAD_DISCONNECTED: "lap_pad_disconnected",
    DEL_STATUS_PRINTER_OFFLINE_OR_BUSY: "printer_offline_or_busy",
    DEL_STATUS_CRITICAL_DATA_ACCESS_ERROR: "critical_data_access_error",
}

_PRINTER_FLAGS = {
    0x01: "delivery_ticket_request",
    0x02: "shift_ticket_request",
    0x04: "diagnostic_ticket_request",
    0x08: "user_print_request",
    0x10: "out_of_paper",
    0x20: "no_print_processor_online",
    0x40: "print_processor_error_or_data_access_error",
    0x80: "printing_started",
}


def decode_printer_status(raw: int | None) -> dict[str, Any]:
    """Decode only the eight printer status bits listed in LCP Rev L p. 59."""
    if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= 0xFF:
        return {"value": raw, "raw": raw, "status": "UNKNOWN", "flags": None}
    return {
        # Keep `value` for clients that consumed the previous raw-only shape.
        "value": raw,
        "raw": raw,
        "status": "OK",
        "flags": {name: bool(raw & bit) for bit, name in _PRINTER_FLAGS.items()},
    }


def decode_machine_status(status: MachineStatus) -> dict[str, Any]:
    """Decode only the status and event bits defined in LCP Revision L."""
    register_state = status.device_status & 0x70
    switch_position = status.device_status & 0x07
    delivery_active = bool(status.delivery_code & DEL_CODE_DELIVERY_ACTIVE)
    flow_active = bool(status.delivery_code & DEL_CODE_FLOW_ACTIVE)
    if status.delivery_code & DEL_CODE_BEGIN_DELIVERY:
        delivery_state = "STARTING"
    elif status.delivery_code & DEL_CODE_NEW_DELIVERY_QUEUED:
        delivery_state = "QUEUED"
    elif delivery_active and flow_active:
        delivery_state = "ACTIVE"
    elif delivery_active:
        delivery_state = "ACTIVE_NO_FLOW"
    else:
        delivery_state = "IDLE"
    errors = {name: bool(status.delivery_status & bit) for bit, name in _STATUS_FLAGS.items()}
    return {
        "machine_state": {
            "value": REGISTER_STATES.get(register_state, "UNKNOWN"),
            "raw": status.device_status,
            "state_bits": f"0x{register_state:02X}",
            "switch_position": SWITCH_POSITIONS.get(switch_position, "UNKNOWN"),
            "switch_bits": f"0x{switch_position:02X}",
            "error_flag": bool(status.device_status & 0x80),
            "status": "OK" if register_state in REGISTER_STATES else "UNKNOWN",
        },
        "delivery_state": {
            "value": delivery_state,
            "delivery_active": delivery_active,
            "flow_active": flow_active,
            "status": "OK",
        },
        "delivery_requests": {
            "end_request": errors["end_request"],
            "status": "OK",
        },
        "register_state_flags": {
            "delivery_starting": bool(status.delivery_code & DEL_CODE_BEGIN_DELIVERY),
            "delivery_active": delivery_active,
            "flow_active": flow_active,
            "delivery_queued": bool(status.delivery_code & DEL_CODE_NEW_DELIVERY_QUEUED),
            "configuration_event": bool(status.delivery_code & DEL_CODE_CONFIGURATION_EVENT),
            "calibration_event": bool(status.delivery_code & DEL_CODE_CALIBRATION_EVENT),
            "raw_delivery_code": status.delivery_code,
        },
        "error_flags": {
            **errors,
            "temperature_error": errors["temperature_hardware_error"] or errors["temperature_out_of_range"],
            "pulser_error": errors["pulser_reversals_error"],
            "power_fail_error": errors["power_failure_over_15_seconds"],
            "raw_delivery_status": status.delivery_status,
        },
        "wm_mode_active": {"value": None, "status": "UNKNOWN"},
        "printer_status": decode_printer_status(status.printer_status),
    }


class DeviceStatusService:
    def __init__(self, device: Any) -> None:
        self.device = device

    def read_status(self) -> dict[str, Any]:
        return decode_machine_status(self.device.get_machine_status())
