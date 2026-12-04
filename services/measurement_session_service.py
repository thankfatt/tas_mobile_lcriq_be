"""Business rules for translating one device measurement into a snapshot."""
from decimal import Decimal
from typing import Any

from services.measurement_service import MeasurementService


def _json_primitive(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {str(key): _json_primitive(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set)):
        return [_json_primitive(item) for item in value]
    return value


class MeasurementSessionService:
    """Own the measurement-to-snapshot mapping; repository owns persistence."""

    @staticmethod
    def read_snapshot_payload(device_runtime) -> dict:
        # The runtime context closes LCP before this service returns. The
        # controller starts its persistence transaction only after this call.
        with device_runtime.device_session() as services:
            measured = MeasurementService(services.device).read_measurements()
            fields = measured["fields"]

            def valid_value(key):
                item = fields.get(key, {})
                return item.get("value") if item.get("status") == "OK" else None

            gross = valid_value("gross_quantity")
            net = valid_value("net_quantity")
            flow = valid_value("flow_rate")
            if gross is None or net is None or flow is None:
                raise ValueError("Device response lacks valid gross, net, or flow measurements")
            return {
                "gross_quantity": gross,
                "net_quantity": net,
                "flow_rate": flow,
                "temperature": valid_value("temperature"),
                "quantity_unit": fields["gross_quantity"].get("unit"),
                "temperature_unit": fields.get("temperature", {}).get("unit"),
                "raw_data": _json_primitive(measured),
            }


measurement_session_service = MeasurementSessionService()
