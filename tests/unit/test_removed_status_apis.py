from api.app import create_app


def test_unneeded_security_and_machine_status_endpoints_are_removed():
    paths = create_app().openapi()["paths"]
    for path in (
        "/api/device/security-level",
        "/api/v1/device/security",
        "/api/device/status",
        "/api/v1/device/status",
    ):
        assert path not in paths
    # Measurement sessions and delivery details remain available.
    assert "/api/v1/measurements/sessions" in paths
    assert "/api/v1/device/delivery-details" in paths
