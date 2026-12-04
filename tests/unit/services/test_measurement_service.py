import struct
from decimal import Decimal

import pytest

from lcp.exceptions import LCPConnectionError
from services.exceptions import DeviceCommandRejectedError
from services.measurement_service import MeasurementService
from services.models import FieldValue


def encoded_fields():
    return {
        39: b"\x00",  # LCP List 14 value 0 means two decimal places.
        38: b"\x01",  # LCP List 4 value 1 means litres.
        41: b"\x01",  # LCP List 11 value 1 means per minute.
        35: b"\x00",  # LCP List 10 value 0 means Celsius.
        2: struct.pack(">i", 12345),
        3: struct.pack(">i", 12300),
        4: struct.pack(">i", 5500),
        17: struct.pack(">i", 10282320),
        18: struct.pack(">i", 0),
        44: struct.pack(">i", 12345),
        45: struct.pack(">i", 12300),
        46: struct.pack(">f", 25.125),
        7: struct.pack(">f", 20.5),
    }


class FakeDevice:
    def __init__(self, fields=None, errors=None):
        self.fields = fields if fields is not None else encoded_fields()
        self.errors = errors or {}
        self.read_fields = []

    def get_field(self, field_number):
        self.read_fields.append(field_number)
        if field_number in self.errors:
            raise self.errors[field_number]
        return FieldValue(field_number, self.fields[field_number], 0, 0)


def test_documented_measurements_decode_field_ids_types_scale_and_units():
    device = FakeDevice()
    result = MeasurementService(device).read_measurements()
    fields = result["fields"]

    assert fields["gross_count"]["sourceField"] == 44
    assert fields["gross_count"]["value"] == Decimal("123.45")
    assert fields["net_count"]["sourceField"] == 45
    assert fields["net_count"]["value"] == Decimal("123.00")
    assert fields["gross_quantity"]["sourceField"] == 2
    assert fields["gross_quantity"]["value"] == Decimal("123.45")
    assert fields["net_quantity"]["sourceField"] == 3
    assert fields["gross_totalizer"]["sourceField"] == 17
    assert fields["gross_totalizer"]["displayValue"] == "102823.20 litre"
    assert fields["net_totalizer"]["sourceField"] == 18
    assert fields["flow_rate"]["sourceField"] == 4
    assert fields["flow_rate"]["displayValue"] == "55.00 litre/minute"
    assert fields["prover_quantity"]["sourceField"] == 46
    assert fields["prover_quantity"]["dataType"] == "SFLOAT+3"
    assert fields["prover_quantity"]["value"] == 25.125
    assert fields["prover_quantity"]["displayValue"] == "25.125 (unit UNKNOWN)"
    assert fields["prover_quantity"]["status"] == "UNKNOWN"
    assert fields["temperature"]["sourceField"] == 7
    assert fields["temperature"]["displayValue"] == "20.5 °C"
    assert fields["density"]["status"] == "UNKNOWN"
    assert fields["density"]["sourceField"] is None
    assert fields["raw_density_temperature"]["status"] == "UNKNOWN"
    assert fields["raw_density_temperature"]["sourceField"] is None
    assert 130 not in device.read_fields
    assert result["data_quality"] == "PARTIAL"
    assert {warning["field"] for warning in result["warnings"]} >= {
        "prover_quantity", "density", "raw_density_temperature"
    }


@pytest.mark.parametrize(("enum_value", "places"), [(0, 2), (1, 1), (2, 0)])
def test_field_39_list_index_controls_volume_decimal_scale(enum_value, places):
    fields = encoded_fields()
    fields[39] = bytes((enum_value,))
    result = MeasurementService(FakeDevice(fields)).read_measurements()
    assert result["fields"]["gross_quantity"]["decimalPlaces"] == places
    assert result["fields"]["gross_quantity"]["value"] == Decimal("12345").scaleb(-places)


def test_unknown_volume_decimal_enum_preserves_raw_without_inventing_value():
    fields = encoded_fields()
    fields[39] = b"\x09"
    result = MeasurementService(FakeDevice(fields)).read_measurements()
    gross = result["fields"]["gross_quantity"]
    assert gross["value"] is None
    assert gross["rawValue"] == 12345
    assert gross["status"] == "UNKNOWN"
    assert result["data_quality"] == "PARTIAL"


def test_temperature_return_code_67_is_unavailable_and_other_fields_survive():
    device = FakeDevice(errors={
        7: DeviceCommandRejectedError(0x20, 67, "Field 7 rejected by device")
    })
    result = MeasurementService(device).read_measurements()
    assert result["fields"]["temperature"]["status"] == "UNAVAILABLE"
    assert result["fields"]["temperature"]["returnCode"] == 67
    assert result["fields"]["gross_quantity"]["status"] == "OK"
    assert 35 not in device.read_fields


def test_wrong_field_width_is_error_and_not_a_zero_measurement():
    fields = encoded_fields()
    fields[2] = b"\x00\x01"
    result = MeasurementService(FakeDevice(fields)).read_measurements()
    assert result["fields"]["gross_quantity"]["value"] is None
    assert result["fields"]["gross_quantity"]["status"] == "ERROR"


def test_transport_failure_propagates_for_runtime_to_close_session():
    device = FakeDevice(errors={39: LCPConnectionError("connection lost")})
    with pytest.raises(LCPConnectionError):
        MeasurementService(device).read_measurements()
