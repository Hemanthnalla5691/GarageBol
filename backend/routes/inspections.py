"""Showroom test-ride inspection endpoints (creates a linked digital job card)."""
from __future__ import annotations

from fastapi import APIRouter, Query

from backend.config import now_ist_iso
from backend.database import get_db
from backend.models import InspectionRequest, serialize
from backend.nlp_parser import parse_transcript
from backend.pricing_engine import (
    build_findings,
    build_job_document,
    insert_job_card,
    load_parts,
    next_inspection_code,
)

router = APIRouter(tags=["inspections"])


@router.post("/api/inspections", status_code=201)
def create_inspection(body: InspectionRequest):
    """Parse a test-ride voice note, save the inspection report and auto-create a linked job card."""
    db = get_db()
    parts = load_parts(db)
    parsed = parse_transcript(body.transcript, parts)
    findings = build_findings(parsed, parts, body.transcript)

    customer_name = (body.customer_name or "").strip() or parsed.customer_name
    inspection = {
        "inspection_code": next_inspection_code(db),
        "registration_number": parsed.registration_number or "UNKNOWN",
        "bike_model": (body.bike_model or "").strip() or parsed.bike_model or "Unknown Bike",
        "customer_name": customer_name,
        "customer_phone": (body.customer_phone or "").strip() or parsed.customer_phone or "",
        "inspector_name": (body.inspector_name or "").strip() or "Showroom Inspector",
        "raw_transcript": parsed.transcript,
        "structured_findings": findings,
        "linked_job_card_id": None,
        "linked_job_card_number": None,
        "created_at": now_ist_iso(),
    }
    res = db.inspections.insert_one(inspection)
    inspection["_id"] = res.inserted_id

    try:
        job = build_job_document(
            db,
            body.transcript,
            "showroom_inspection",
            parsed=parsed,
            parts=parts,
            customer_name=customer_name,
            customer_phone=inspection["customer_phone"],
            bike_model=inspection["bike_model"],
            inspection_id=str(res.inserted_id),
        )
        insert_job_card(db, job)
    except Exception:
        db.inspections.delete_one({"_id": res.inserted_id})  # keep both collections consistent
        raise

    inspection["linked_job_card_id"] = str(job["_id"])
    inspection["linked_job_card_number"] = job["job_card_number"]
    db.inspections.update_one(
        {"_id": res.inserted_id},
        {"$set": {
            "linked_job_card_id": inspection["linked_job_card_id"],
            "linked_job_card_number": inspection["linked_job_card_number"],
        }},
    )
    out = serialize(inspection)
    out["job_card"] = serialize(job)
    return out


@router.get("/api/inspections")
def list_inspections(limit: int = Query(30, ge=1, le=200)):
    docs = get_db().inspections.find({}).sort("created_at", -1).limit(limit)
    return serialize(list(docs))
