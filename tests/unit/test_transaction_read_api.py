from api.app import create_app


def test_unused_transaction_ticket_and_delivery_status_endpoints_are_removed():
    paths = create_app().openapi()["paths"]
    removed = (
        "/api/transactions",
        "/api/v1/transactions/oldest",
        "/api/transactions/acknowledge",
        "/api/transactions/last-delivery",
        "/api/ticket",
    )
    for path in removed:
        assert path not in paths
    assert "/api/delivery/status" not in paths
    assert "/api/delivery/preset" in paths
    assert "/api/delivery/start" in paths
    assert "/api/delivery/stop" in paths
    assert "/api/delivery/end" in paths
    assert "/api/v1/dashboard" in paths
