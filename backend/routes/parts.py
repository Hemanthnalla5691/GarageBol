"""Spare-parts catalogue endpoints (MongoDB Atlas ``spare_parts`` collection)."""
from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, HTTPException

from backend.config import now_ist_iso
from backend.database import get_db
from backend.models import PartCreate, serialize
from pymongo.errors import DuplicateKeyError

router = APIRouter(tags=["parts"])


@router.get("/api/parts")
def list_parts(q: Optional[str] = None, category: Optional[str] = None):
    query: dict = {}
    if category:
        query["category"] = category
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [{"name": rx}, {"part_code": rx}, {"keywords": rx}]
    return serialize(list(get_db().spare_parts.find(query).sort("name", 1)))


@router.post("/api/parts", status_code=201)
def add_part(body: PartCreate):
    keywords = [k.strip().lower() for k in body.keywords if k and k.strip()]
    if not keywords:
        keywords = [body.name.strip().lower()]
    doc = {
        "part_code": body.part_code,
        "name": body.name.strip(),
        "price": body.price,
        "category": body.category,
        "keywords": keywords,
        "is_optional_default": body.is_optional_default,
        "active": True,
        "created_at": now_ist_iso(),
    }
    try:
        res = get_db().spare_parts.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail=f"Part code {body.part_code} already exists")
    doc["_id"] = res.inserted_id
    return serialize(doc)
