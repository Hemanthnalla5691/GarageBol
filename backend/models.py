"""Pydantic v2 request models + ObjectId -> str serialisation helpers."""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal, Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

FaultStatus = Literal["reported_only", "needs_inspection", "confirmed_fault"]
ItemType = Literal["part", "labour", "additional"]
JobSource = Literal["voice_dashboard", "sample_input", "showroom_inspection"]
JobStatus = Literal["Waiting Approval", "On Ramp", "Ready for Delivery", "Delivered", "Rejected"]
MAX_PRICE = 1_000_000


# --------------------------------------------------------------------------- helpers
def serialize(obj: Any) -> Any:
    """Recursively convert Mongo documents to JSON-safe data (`_id` -> `id`, ObjectId -> str)."""
    if isinstance(obj, ObjectId):
        return str(obj)
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for key, value in obj.items():
            if key == "_id":
                out["id"] = str(value)
            else:
                out[key] = serialize(value)
        return out
    if isinstance(obj, (list, tuple)):
        return [serialize(v) for v in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    return obj


def to_object_id(value: str, label: str = "id") -> ObjectId:
    try:
        return ObjectId(str(value))
    except (InvalidId, TypeError):
        raise HTTPException(status_code=404, detail=f"Invalid {label}: {value!r}")


def new_item_id() -> str:
    return uuid.uuid4().hex[:8]


def _clean_phone(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    digits = re.sub(r"\D", "", value)
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    return digits[-10:] if digits else ""


# --------------------------------------------------------------------------- request models
class VoiceParseRequest(BaseModel):
    transcript: str = Field(min_length=3, max_length=3000)
    source: JobSource = "voice_dashboard"
    customer_phone: Optional[str] = Field(default=None, max_length=20)
    customer_name: Optional[str] = Field(default=None, max_length=80)

    @field_validator("transcript")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("transcript is too short")
        return v

    @field_validator("customer_phone")
    @classmethod
    def _phone(cls, v: Optional[str]) -> Optional[str]:
        return _clean_phone(v)


class LineItemIn(BaseModel):
    item_id: Optional[str] = None
    reported_issue: str = Field(default="", max_length=300)
    part_name: str = Field(min_length=1, max_length=120)
    item_type: ItemType = "part"
    fault_status: FaultStatus = "reported_only"
    needs_inspection: bool = False
    unit_price: int = Field(default=0, ge=0, le=MAX_PRICE)
    is_optional: bool = False
    customer_approved: bool = False
    is_revision_item: bool = False
    is_custom_customer_issue: bool = False
    needs_final_mechanic_pricing: bool = False
    part_code: Optional[str] = None


class EstimateUpdate(BaseModel):
    line_items: list[LineItemIn] = Field(max_length=100)
    labour_charges: Optional[int] = Field(default=None, ge=0, le=MAX_PRICE)
    customer_name: Optional[str] = Field(default=None, max_length=80)
    customer_phone: Optional[str] = Field(default=None, max_length=20)
    bike_model: Optional[str] = Field(default=None, max_length=60)
    registration_number: Optional[str] = Field(default=None, max_length=20)
    customer_notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("customer_phone")
    @classmethod
    def _phone(cls, v: Optional[str]) -> Optional[str]:
        return _clean_phone(v)


class CustomerAction(BaseModel):
    action: Literal["approve", "reject"]
    optional_selection: dict[str, bool] = Field(default_factory=dict)
    remark: str = Field(default="", max_length=500)


class CustomerCustomizeRequest(BaseModel):
    keep_item_ids: list[str] = Field(default_factory=list)
    added_part_codes: list[str] = Field(default_factory=list)
    custom_issues: list[str] = Field(default_factory=list, max_length=10)
    remark: str = Field(default="", max_length=500)
    auto_approve: bool = False


class WhatsAppReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)


class FinalItemPricesRequest(BaseModel):
    item_prices: dict[str, int] = Field(default_factory=dict)
    remark: str = Field(default="", max_length=500)


class RevisedItemIn(BaseModel):
    part_name: str = Field(min_length=1, max_length=120)
    unit_price: int = Field(ge=0, le=MAX_PRICE)
    item_type: ItemType = "part"
    reported_issue: str = Field(default="", max_length=300)


class RevisedEstimateRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    items: list[RevisedItemIn] = Field(min_length=1, max_length=20)


class RevisedEstimateAction(BaseModel):
    action: Literal["approve", "decline"]
    remark: str = Field(default="", max_length=500)


class AssignRequest(BaseModel):
    mechanic_id: str = Field(min_length=1)


class StatusUpdate(BaseModel):
    status: Literal["Waiting Approval", "On Ramp", "Ready for Delivery", "Delivered"]
    final_cost: Optional[int] = Field(default=None, ge=0, le=MAX_PRICE * 10)


class FaultUpdate(BaseModel):
    item_id: str
    confirmed: bool


class InspectionRequest(BaseModel):
    transcript: str = Field(min_length=3, max_length=3000)
    inspector_name: Optional[str] = Field(default=None, max_length=80)
    bike_model: Optional[str] = Field(default=None, max_length=60)
    customer_name: Optional[str] = Field(default=None, max_length=80)
    customer_phone: Optional[str] = Field(default=None, max_length=20)

    @field_validator("transcript")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("transcript is too short")
        return v

    @field_validator("customer_phone")
    @classmethod
    def _phone(cls, v: Optional[str]) -> Optional[str]:
        return _clean_phone(v)


class PartCreate(BaseModel):
    part_code: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=2, max_length=80)
    price: int = Field(ge=0, le=MAX_PRICE)
    category: Literal["part", "labour", "service"] = "part"
    keywords: list[str] = Field(default_factory=list, max_length=40)
    is_optional_default: bool = False

    @field_validator("part_code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = re.sub(r"[^A-Za-z0-9_]", "_", v.strip()).upper()
        if len(v) < 2:
            raise ValueError("part_code must have at least 2 letters/digits")
        return v
