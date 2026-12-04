"""Pydantic request schemas cho các thao tác HTTP."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PresetRequest(ApiModel):
    value: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=4)]
    field_number: Annotated[int, Field(default=5, ge=5, le=6)]

    @field_validator("field_number")
    @classmethod
    def validate_preset_field(cls, value: int) -> int:
        if value not in (5, 6):
            raise ValueError("field_number chỉ được là 5 (Gross) hoặc 6 (Net)")
        return value


class StartDeliveryRequest(ApiModel):
    command_id: UUID
    # preset_volume giữ tương thích với request body cũ của lcp_reader.py.
    preset_value: Annotated[Decimal | None, Field(default=None, gt=0, max_digits=12, decimal_places=4)] = None
    preset_volume: Annotated[Decimal | None, Field(default=None, gt=0, max_digits=12, decimal_places=4)] = None
    preset_field: Annotated[int, Field(default=5, ge=5, le=6)] = 5

    @model_validator(mode="after")
    def validate_request(self) -> "StartDeliveryRequest":
        if self.preset_value is not None and self.preset_volume is not None:
            raise ValueError("Chỉ gửi một trong preset_value hoặc preset_volume")
        if self.preset_field not in (5, 6):
            raise ValueError("preset_field chỉ được là 5 (Gross) hoặc 6 (Net)")
        return self

    @property
    def effective_preset(self) -> Decimal | None:
        return self.preset_value if self.preset_value is not None else self.preset_volume


class DeliveryCommandRequest(ApiModel):
    command_id: UUID


class AcknowledgeTransactionRequest(ApiModel):
    expected_sale_number: int
    confirm: bool = False


class MessageResponse(BaseModel):
    success: bool = True
    message: str


class DeviceSnapshotMeta(BaseModel):
    timestamp: str
    data_quality: str
    warnings: list[dict[str, object] | str] = Field(default_factory=list)


class DeviceSnapshotResponse(BaseModel):
    """Versioned dashboard contract; raw protocol diagnostics stay opt-in."""

    success: bool = True
    data: dict[str, object]
    meta: DeviceSnapshotMeta
