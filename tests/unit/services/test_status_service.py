from services.models import MachineStatus
from services.status_service import DeviceStatusService, decode_machine_status, decode_printer_status


def test_decode_machine_status_and_documented_event_error_flags():
    # Device state 0x20 = end-delivery; delivery code has active/flow/config/cal bits.
    result = decode_machine_status(MachineStatus(0, 0x21, 0, 0x0852, 0x600C))
    assert result["machine_state"]["value"] == "IDLE_END_DELIVERY_STATE"
    assert result["machine_state"]["switch_position"] == "RUN"
    assert result["delivery_state"]["value"] == "ACTIVE"
    assert result["register_state_flags"]["configuration_event"] is True
    assert result["register_state_flags"]["calibration_event"] is True
    assert result["error_flags"]["pulser_error"] is True
    assert result["error_flags"]["power_fail_error"] is True
    assert result["error_flags"]["temperature_error"] is True
    assert result["wm_mode_active"] == {"value": None, "status": "UNKNOWN"}


def test_unknown_register_state_is_not_guessed():
    result = decode_machine_status(MachineStatus(0, 0x71, 0, 0, 0))
    assert result["machine_state"]["value"] == "UNKNOWN"
    assert result["machine_state"]["status"] == "UNKNOWN"


class FakeDeviceService:
    def get_machine_status(self):
        return MachineStatus(0, 0x21, 0, 0, 0)


def test_status_service_uses_existing_device_service():
    result = DeviceStatusService(FakeDeviceService()).read_status()
    assert result["delivery_state"]["value"] == "IDLE"


def test_end_request_is_reported_separately_from_idle_delivery_code():
    result = decode_machine_status(MachineStatus(0, 0x21, 0, 0x0400, 0))
    assert result["delivery_state"]["value"] == "IDLE"
    assert result["delivery_state"]["status"] == "OK"
    assert result["delivery_requests"] == {
        "end_request": True, "status": "OK"
    }


def test_printer_status_zero_has_all_documented_flags_clear():
    decoded = decode_printer_status(0)
    assert decoded["raw"] == 0
    assert decoded["status"] == "OK"
    assert decoded["flags"] and not any(decoded["flags"].values())
    assert "ready" not in decoded["flags"]


def test_printer_status_individual_bits_and_combination():
    names = [
        "delivery_ticket_request", "shift_ticket_request", "diagnostic_ticket_request",
        "user_print_request", "out_of_paper", "no_print_processor_online",
        "print_processor_error_or_data_access_error", "printing_started",
    ]
    for bit, name in enumerate(names):
        decoded = decode_printer_status(1 << bit)
        assert decoded["flags"][name] is True
        assert sum(decoded["flags"].values()) == 1
    combined = decode_printer_status(0x91)
    assert combined["flags"]["delivery_ticket_request"] is True
    assert combined["flags"]["out_of_paper"] is True
    assert combined["flags"]["printing_started"] is True
    assert sum(combined["flags"].values()) == 3


def test_invalid_printer_status_is_unknown():
    assert decode_printer_status(None) == {
        "value": None, "raw": None, "status": "UNKNOWN", "flags": None
    }
    assert decode_printer_status(256)["status"] == "UNKNOWN"
    assert decode_printer_status(True)["status"] == "UNKNOWN"
