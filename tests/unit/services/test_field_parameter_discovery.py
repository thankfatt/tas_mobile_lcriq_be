from types import SimpleNamespace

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
