from api.log_store import LogStore


def test_log_store_filters_each_table_by_exact_device_id(tmp_path):
    store = LogStore(str(tmp_path / "logs.sqlite3"))

    store.record_system_log(
        device_id="LCR-1",
        level="INFO",
        source="test",
        message="first system event",
    )
    store.record_system_log(
        device_id="LCR-2",
        level="INFO",
        source="test",
        message="other device",
    )
    store.record_device_log(
        device_id="LCR-1",
        action="GET /api/v1/device/dashboard",
        result="SUCCESS",
        details="HTTP 200",
    )

    assert [
        row["message"] for row in store.read_system_logs("LCR-1", limit=10, offset=0)
    ] == ["first system event"]
    assert [
        row["device_id"] for row in store.read_device_logs("LCR-1", limit=10, offset=0)
    ] == ["LCR-1"]
