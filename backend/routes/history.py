"""Cloud vehicle service history search across ``job_cards`` and ``inspections``."""
from __future__ import annotations

import re

from fastapi import APIRouter, Query

from backend.database import get_db
from backend.models import serialize

router = APIRouter(tags=["history"])


def _reg_key(reg: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (reg or "").upper())


def _build_query(q: str) -> dict:
    q = q.strip()
    if not q:
        return {}
    clauses = [{"customer_name": {"$regex": re.escape(q), "$options": "i"}},
               {"registration_number": {"$regex": re.escape(q), "$options": "i"}}]
    alnum = re.sub(r"[^A-Za-z0-9]", "", q)
    if len(alnum) >= 2:
        # "ap05cx4412", "AP05-CX-4412" and "ap05 cx 4412" all find "AP05 CX 4412"
        pattern = r"\s*".join(re.escape(ch) for ch in alnum)
        clauses.append({"registration_number": {"$regex": pattern, "$options": "i"}})
    return {"$or": clauses}


@router.get("/api/history/search")
def search_history(q: str = Query("", max_length=60), limit: int = Query(200, ge=1, le=500)):
    db = get_db()
    query = _build_query(q)
    jobs = list(db.job_cards.find(query).sort("created_at", -1).limit(limit if q.strip() else 40))
    inspections = list(db.inspections.find(query).sort("created_at", -1).limit(100))

    vehicles: dict[str, dict] = {}

    def bucket(reg: str, model: str, customer: str) -> dict:
        key = _reg_key(reg) or "UNKNOWN"
        if key not in vehicles:
            vehicles[key] = {
                "registration_number": reg,
                "bike_model": model,
                "customer_name": customer,
                "visits": [],
                "inspections": [],
                "last_visit": "",
            }
        return vehicles[key]

    for job in jobs:  # newest first, so the first one seen supplies the headline details
        b = bucket(job["registration_number"], job["bike_model"], job["customer_name"])
        b["visits"].append(serialize(job))
        b["last_visit"] = max(b["last_visit"], job["created_at"])
    for insp in inspections:
        b = bucket(insp["registration_number"], insp["bike_model"], insp["customer_name"])
        b["inspections"].append(serialize(insp))
        b["last_visit"] = max(b["last_visit"], insp["created_at"])

    result = sorted(vehicles.values(), key=lambda v: v["last_visit"], reverse=True)
    for v in result:
        v["total_visits"] = len(v["visits"])
    return {"query": q, "count": len(result), "vehicles": result}
