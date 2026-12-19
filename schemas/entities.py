from decimal import Decimal
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import ClassVar, Literal


class UserCreate(BaseModel):
    username: str
    password: str = Field(min_length=10)
    full_name: str | None = None
    email: str | None = None
    role: Literal["ADMIN", "OPERATOR", "DISPATCHER"] = "OPERATOR"


class DriverCreate(BaseModel):
    driver_code: str
    full_name: str
    phone: str | None = None
    license_number: str | None = None
    company_name: str | None = None


class VehicleCreate(BaseModel):
    license_plate: str
    tanker_code: str | None = None
    capacity: Decimal | None = None
    capacity_unit: str | None = None
    company_name: str | None = None


class DeviceCreate(BaseModel):
    device_code: str
    device_name: str
    host: str
    port: int = Field(ge=1, le=65535)
    to_node: int = Field(ge=0, le=255)
    from_node: int = Field(ge=1, le=255)


class _PartialUpdate(BaseModel):
    """PATCH body: every field optional, unknown keys rejected.

    Columns that are NOT NULL in the database may be omitted but not set to
    null explicitly; listing them in ``not_null_fields`` turns that into a 422
    instead of a database constraint error.
    """

    model_config = ConfigDict(extra="forbid")
    not_null_fields: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def _reject_explicit_nulls(self):
        for name in self.not_null_fields:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} không được để null")
        return self


class UserUpdate(_PartialUpdate):
    not_null_fields = ("username", "role", "is_active")
    username: str | None = Field(default=None, min_length=1)
    full_name: str | None = None
    email: str | None = None
    role: Literal["ADMIN", "OPERATOR", "DISPATCHER"] | None = None
    is_active: bool | None = None


class DriverUpdate(_PartialUpdate):
    not_null_fields = ("driver_code", "full_name", "is_active")
    driver_code: str | None = Field(default=None, min_length=1)
    full_name: str | None = Field(default=None, min_length=1)
    phone: str | None = None
    license_number: str | None = None
    company_name: str | None = None
    is_active: bool | None = None


class VehicleUpdate(_PartialUpdate):
    not_null_fields = ("license_plate", "is_active")
    license_plate: str | None = Field(default=None, min_length=1)
    tanker_code: str | None = None
    capacity: Decimal | None = None
    capacity_unit: str | None = None
    company_name: str | None = None
    is_active: bool | None = None


class DeviceUpdate(_PartialUpdate):
    not_null_fields = ("device_code", "device_name", "host", "port", "to_node", "from_node", "is_active")
    device_code: str | None = Field(default=None, min_length=1)
    device_name: str | None = Field(default=None, min_length=1)
    host: str | None = Field(default=None, min_length=1)
    port: int | None = Field(default=None, ge=1, le=65535)
    to_node: int | None = Field(default=None, ge=0, le=255)
    from_node: int | None = Field(default=None, ge=1, le=255)
    is_active: bool | None = None


class RfidScanPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epc: str = Field(min_length=1, max_length=64)
    rssi: int | None = None
    antenna: int | None = None
    timestamp: datetime | None = None
    deviceId: str | None = Field(default=None, max_length=64)
    reader: str | None = Field(default=None, max_length=128)


class StatusUpdate(BaseModel):
    # StrictBool: only JSON true/false; the string "false" is rejected (422)
    # instead of being coerced the way bool("false") == True used to be.
    model_config = ConfigDict(extra="forbid", strict=True)
    is_active: bool


class SessionCreate(BaseModel):
    session_code: str
    operator_id: int | None = None
    driver_id: int
    vehicle_id: int
    device_id: int
    preset: str | None = Field(default=None, max_length=80)
    target_quantity: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    target_quantity_unit: str | None = Field(default=None, max_length=50)


class RegistrationCreate(BaseModel):
    """Trip booked in advance by a dispatcher; the bay operator accepts it later."""
    session_code: str | None = Field(default=None, min_length=1, max_length=100)
    driver_id: int
    vehicle_id: int
    device_id: int | None = None
    target_quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    target_quantity_unit: str | None = Field(default=None, max_length=50)
    preset: str | None = Field(default=None, max_length=80)


class SessionPlanUpdate(BaseModel):
    preset: str | None = Field(default=None, max_length=80)
    target_quantity: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    target_quantity_unit: str | None = Field(default=None, max_length=50)


class NoteCreate(BaseModel):
    operator_id: int | None = None
    content: str = Field(min_length=1)
