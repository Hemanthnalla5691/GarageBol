"""Mechanic roster with live active-job counts."""
from __future__ import annotations

from fastapi import APIRouter

from backend.database import get_db
from backend.models import serialize

router = APIRouter(tags=["mechanics"])


@router.get("/api/mechanics")
def list_mechanics():
    db = get_db()
    counts: dict[str, dict[str, int]] = {}
    for job in db.job_cards.find(
        {"status": {"$in": ["On Ramp", "Ready for Delivery"]}, "assigned_mechanic_id": {"$ne": None}},
        {"status": 1, "assigned_mechanic_id": 1},
    ):
        bucket = counts.setdefault(job["assigned_mechanic_id"], {"On Ramp": 0, "Ready for Delivery": 0})
        bucket[job["status"]] += 1
    out = []
    for mech in db.mechanics.find({"is_active": {"$ne": False}}).sort("code", 1):
        data = serialize(mech)
        bucket = counts.get(data["id"], {})
        data["active_jobs"] = bucket.get("On Ramp", 0)
        data["ready_jobs"] = bucket.get("Ready for Delivery", 0)
        out.append(data)
    return out
