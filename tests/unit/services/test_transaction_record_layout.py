from types import SimpleNamespace

import pytest

from services.exceptions import InvalidDeviceResponseError
from services.transaction_service import TransactionService


class Client:
    is_connected = True
    latest_exchange = None
    def __init__(self, payload): self.payload = payload
    def send_command(self, request):
        assert request == b"\x2a"
        return SimpleNamespace(payload=self.payload)


def payload(length=0x2F):
    data = bytearray(length)
    data[0] = 0
    date_time = b"SHIFT-TIME-FIELD\x00\x00"
    data[0x1D:min(0x1D+0x12, length)] = date_time[:max(0, length-0x1D)]
    return bytes(data)


def test_documented_47_byte_record_extracts_full_datetime_field():
    record = TransactionService(Client(payload())).get_oldest_transaction()
    assert len(record.raw_payload) == 0x2F
    assert record.date_time == "SHIFT-TIME-FIELD"


def test_46_byte_record_is_truncated():
    with pytest.raises(InvalidDeviceResponseError, match="47 byte"):
        TransactionService(Client(payload(0x2E))).get_oldest_transaction()


def test_extra_trailing_bytes_are_preserved_and_accepted():
    data = payload(0x31)
    record = TransactionService(Client(data)).get_oldest_transaction()
    assert record.raw_payload == data
    assert record.date_time == "SHIFT-TIME-FIELD"
