import pytest

from services.exceptions import InvalidDeviceResponseError
from services.security_service import SecurityService, decode_security_field


@pytest.mark.parametrize(("field", "raw", "value", "display"), [
    (19, b"\x00", 0, "MM/DD/YY"), (19, b"\x01", 1, "DD/MM/YY"),
    (73, b"\x00", 0, "LOCKED"), (73, b"\x01", 1, "UNLOCKED"),
    (275, b"\x00", 0, "NONE"), (275, b"\x01", 1, "MAIN_MENU"),
    (275, b"\x02", 2, "SETUP_MENU"),
])
def test_decode_security_list_fields(field, raw, value, display):
    assert decode_security_field(field, raw) == {"value": value, "displayValue": display}


def test_unknown_enum_is_preserved_and_labeled_unknown():
    assert decode_security_field(73, b"\x09") == {"value": 9, "displayValue": "UNKNOWN"}


@pytest.mark.parametrize("raw", [b"", b"\x00\x01"])
def test_decoder_rejects_wrong_width(raw):
    with pytest.raises(InvalidDeviceResponseError):
        decode_security_field(19, raw)


class FakeDevice:
    def get_field(self, n):
        from services.models import FieldValue
        return FieldValue(n, {19: b"\x01", 73: b"\x00"}[n], 0, 0)

    def get_extended_field(self, n):
        from services.models import FieldValue
        assert n == 275
        return FieldValue(n, b"\x02", 0, 0)


def test_security_service_uses_expected_fields_and_decodes_values():
    data = SecurityService(FakeDevice()).read_security()
    assert data["date_format"] == {"value": 1, "displayValue": "DD/MM/YY", "sourceField": 19, "status": "OK"}
    assert data["user_security"]["displayValue"] == "LOCKED"
    assert data["menu_access_protection"]["displayValue"] == "SETUP_MENU"
