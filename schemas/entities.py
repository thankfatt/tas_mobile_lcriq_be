from decimal import Decimal
from pydantic import BaseModel, Field
from typing import Literal


class UserCreate(BaseModel):
    username: str
    password: str = Field(min_length=10)
    full_name: str | None = None
    email: str | None = None
    role: Literal["ADMIN", "OPERATOR"] = "OPERATOR"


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


class SessionCreate(BaseModel):
    session_code: str
    operator_id: int | None = None
    driver_id: int
    vehicle_id: int
    device_id: int
    preset: str | None = Field(default=None, max_length=80)
    target_quantity: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    target_quantity_unit: str | None = Field(default=None, max_length=50)


class SessionPlanUpdate(BaseModel):
    preset: str | None = Field(default=None, max_length=80)
    target_quantity: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    target_quantity_unit: str | None = Field(default=None, max_length=50)


class NoteCreate(BaseModel):
    operator_id: int | None = None
    content: str = Field(min_length=1)
