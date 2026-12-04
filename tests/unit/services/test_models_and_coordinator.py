from __future__ import annotations

import threading
import time

from services.coordinator import DeviceOperationCoordinator
from services.models import DeliveryStatus
from services.constants import DEL_CODE_DELIVERY_ACTIVE, DEL_CODE_FLOW_ACTIVE


def test_paused_state_means_delivery_active_but_flow_inactive():
    status = DeliveryStatus(
        return_code=0,
        device_status=0,
        delivery_status=0,
        delivery_code=DEL_CODE_DELIVERY_ACTIVE,
    )
    assert status.delivery_active is True
    assert status.flow_active is False
    assert status.is_paused is True


def test_active_flow_is_not_paused():
    status = DeliveryStatus(
        return_code=0,
        device_status=0,
        delivery_status=0,
        delivery_code=DEL_CODE_DELIVERY_ACTIVE | DEL_CODE_FLOW_ACTIVE,
    )
    assert status.is_paused is False


def test_coordinator_serializes_whole_business_operations():
    coordinator = DeviceOperationCoordinator()
    order: list[str] = []
    entered = threading.Event()

    def first_operation():
        with coordinator.operation("first"):
            order.append("first-start")
            entered.set()
            time.sleep(0.05)
            order.append("first-end")

    def second_operation():
        entered.wait(timeout=1)
        with coordinator.operation("second"):
            order.append("second-start")
            order.append("second-end")

    first = threading.Thread(target=first_operation)
    second = threading.Thread(target=second_operation)
    first.start()
    second.start()
    first.join(timeout=1)
    second.join(timeout=1)

    assert order == ["first-start", "first-end", "second-start", "second-end"]
