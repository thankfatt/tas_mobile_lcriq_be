from types import SimpleNamespace
import pytest

from services.device_service import DeviceService


class FakeClient:
    is_connected = True

    def __init__(self):
        self.requests = []

    def send_command(self, request: bytes):
        self.requests.append(request)
        _, parameter, block = request
        # One block containing two fields, then an empty terminal block.
        if block == 0:
            data = {0: b"\x01\x02", 1: b"\x04\x04", 2: b"\x00\x01"}[parameter]
        else:
            data = b""
        return SimpleNamespace(payload=b"\x00\x00" + data, return_code=0)


def test_discovers_field_parameters_without_fixed_field_count():
    client = FakeClient()
    service = DeviceService(client)

    catalog = service.discover_lcr_iq_field_parameters()

    assert catalog.complete is True
    assert catalog.field_count == 2
    assert catalog.field_types == (1, 2)
    assert catalog.field_widths == (4, 4)
    assert catalog.edit_security_levels == (0, 1)
    assert catalog.blocks_read == 2
    assert client.requests == [
        b"\x7a\x00\x00", b"\x7a\x00\x01",
        b"\x7a\x01\x00", b"\x7a\x01\x01",
        b"\x7a\x02\x00", b"\x7a\x02\x01",
    ]


class SetFieldFakeClient:
    is_connected = True

    def __init__(self):
        self.requests = []

    def send_command(self, request: bytes):
        self.requests.append(request)
        return SimpleNamespace(payload=b"\x00\x00", return_code=0)


@pytest.mark.parametrize(("product_id", "field_value"), [(1, 0), (16, 15)])
def test_set_product_number_sends_one_based_id_minus_one(product_id, field_value):
    client = SetFieldFakeClient()
    service = DeviceService(client)

    result = service.set_product_number(product_id)

    assert client.requests == [bytes((0x21, 0, field_value))]
    assert result.raw == bytes((field_value,))


@pytest.mark.parametrize("product_id", [0, 17, -1])
def test_set_product_number_rejects_out_of_range_product_id(product_id):
    service = DeviceService(SetFieldFakeClient())

    with pytest.raises(ValueError, match="1\\.\\.16"):
        service.set_product_number(product_id)
