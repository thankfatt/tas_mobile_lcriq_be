import json

from api.app import _error


def test_error_envelope_has_additive_meta_without_losing_existing_fields():
    response = _error("DEVICE_TIMEOUT", "timeout", 504)
    body = json.loads(response.body)
    assert response.status_code == 504
    assert body["success"] is False
    assert body["error"] == {"code": "DEVICE_TIMEOUT", "message": "timeout"}
    assert body["meta"] == {"data_quality": "ERROR", "session_closed": True}


def test_error_details_remain_serializable_and_stack_is_not_added():
    response = _error("DEVICE_COMMAND_REJECTED", "rejected", 422, {"return_code": 67})
    body = json.loads(response.body)
    assert body["error"]["details"] == {"return_code": 67}
    assert "traceback" not in response.body.decode().lower()
