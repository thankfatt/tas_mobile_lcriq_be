"""Shared decoding for the LCP List 14 volume decimal setting."""

from __future__ import annotations


VOLUME_DECIMAL_PLACES_BY_LIST_VALUE = {
    0: 2,
    1: 1,
    2: 0,
}


def volume_decimal_places(list_value: int) -> int | None:
    """Map a Field 39 List 14 value to displayed decimal places.

    ``None`` means the device returned an enum value not defined by LCP
    Revision L; callers must not treat the enum index as a decimal count.
    """
    return VOLUME_DECIMAL_PLACES_BY_LIST_VALUE.get(list_value)
