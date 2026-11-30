"""Pricing engine: MongoDB spare-part matching, labour logic, amber "Needs Inspection"
detection and all total / approval maths for job cards."""
from __future__ import annotations

from typing import Any, Optional

from pymongo import ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from backend.config import format_inr, now_ist, now_ist_iso
from backend.models import new_item_id
from backend.nlp_parser import (
    DIAGNOSTIC_RULES,
    Hit,
    ParseResult,
    diagnostic_context,
    parse_transcript,
)

APPROVED_STATES = ("Approved", "Partially Approved")

FALLBACK_LABOUR = {
    "STD_LABOUR": ("Standard Service Labour", 300),
    "FULL_SERVICE": ("Full Service Package Labour", 500),
}

# severity used in showroom inspection reports for matched catalogue parts
PART_SEVERITY = {
    "REAR_BRAKE_SHOE": "High", "DISC_BRAKE_PAD": "High", "CLUTCH_CABLE": "Medium",
    "CHAIN_SPROCKET": "Medium", "TYRE_PUNCTURE": "Medium", "HORN_UNIT": "Low",
    "INDICATOR_BULB": "Low", "ENGINE_OIL": "Low", "AIR_FILTER": "Low", "GENERAL_WASH": "Low",
    "SPARK_PLUG": "Medium", "BATTERY_CHARGE": "Medium",
}


# --------------------------------------------------------------------------- items
def make_item(
    *,
    part_name: str,
    unit_price: int = 0,
    reported_issue: str = "",
    item_type: str = "part",
    fault_status: str = "reported_only",
    needs_inspection: bool = False,
    is_optional: bool = False,
    customer_approved: bool = False,
    is_revision_item: bool = False,
    is_custom_customer_issue: bool = False,
    needs_final_mechanic_pricing: bool = False,
    part_code: Optional[str] = None,
    item_id: Optional[str] = None,
) -> dict[str, Any]:
    return {
        "item_id": item_id or new_item_id(),
        "reported_issue": reported_issue,
        "part_name": part_name,
        "item_type": item_type,
        "fault_status": fault_status,
        "needs_inspection": needs_inspection,
        "unit_price": int(unit_price),
        "is_optional": is_optional,
        "customer_approved": customer_approved,
        "is_revision_item": is_revision_item,
        "is_custom_customer_issue": is_custom_customer_issue,
        "needs_final_mechanic_pricing": needs_final_mechanic_pricing,
        "part_code": part_code,
    }


def load_parts(db: Database) -> list[dict]:
    return list(db.spare_parts.find({"active": {"$ne": False}}))


def items_from_parse(result: ParseResult, parts: list[dict]) -> list[dict]:
    """Turn a ParseResult into line items (parts, amber diagnostics, one labour line)."""
    by_code = {p["part_code"]: p for p in parts}
    items: list[dict] = []

    for hit in result.part_hits:
        part = by_code[hit.key]
        items.append(
            make_item(
                part_name=part["name"],
                unit_price=part["price"],
                reported_issue=hit.phrase,
                item_type="labour" if part.get("category") == "labour" else "part",
                fault_status="reported_only",       # NEVER pre-confirmed
                is_optional=bool(part.get("is_optional_default")),
                part_code=part["part_code"],
            )
        )

    for hit in result.diag_hits:
        label, _component, _sev, _action = DIAGNOSTIC_RULES[hit.key]
        items.append(
            make_item(
                part_name=f"Diagnosis & Repair - {label}",
                unit_price=0,                        # advisor sets a quick price
                reported_issue=hit.phrase,
                item_type="additional",
                fault_status="needs_inspection",
                needs_inspection=True,
            )
        )

    labour = by_code.get(result.labour_code)
    name, price = (labour["name"], labour["price"]) if labour else FALLBACK_LABOUR[result.labour_code]
    items.append(
        make_item(
            part_name=name,
            unit_price=price,
            reported_issue="Full service" if result.full_service else "Standard service labour",
            item_type="labour",
            fault_status="reported_only",
            part_code=result.labour_code,
        )
    )
    return items


# --------------------------------------------------------------------------- totals
def recalc_totals(job: dict) -> dict:
    """Recompute every derived money field of a job card (in place) and return it."""
    items = job.get("line_items", [])
    base = [i for i in items if not i.get("is_revision_item")]
    job["estimated_total"] = sum(int(i["unit_price"]) for i in base)
    job["labour_charges"] = sum(int(i["unit_price"]) for i in items if i["item_type"] == "labour")
    job["additional_charges"] = sum(int(i["unit_price"]) for i in items if i["item_type"] == "additional")
    job["parts_total"] = sum(int(i["unit_price"]) for i in items if i["item_type"] == "part")
    if job.get("approval_status") in APPROVED_STATES + ("Revision Pending",):
        job["approved_total"] = sum(int(i["unit_price"]) for i in items if i.get("customer_approved"))
    else:
        job["approved_total"] = 0
    return job


def approved_total_for(items: list[dict], selection: dict[str, bool] | None = None) -> int:
    """Live approved total: required items + optional items the customer ticked."""
    selection = selection or {}
    total = 0
    for i in items:
        if i.get("is_revision_item"):
            continue
        if i.get("is_optional"):
            if selection.get(i["item_id"], True):
                total += int(i["unit_price"])
        else:
            total += int(i["unit_price"])
    return total


# --------------------------------------------------------------------------- numbering & persistence
def next_sequence(db: Database, key: str) -> int:
    doc = db.counters.find_one_and_update(
        {"_id": key}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER
    )
    return int(doc["seq"])


def next_job_card_number(db: Database) -> str:
    year = now_ist().year
    return f"GB-{year}-{next_sequence(db, f'job_card_{year}'):04d}"


def next_inspection_code(db: Database) -> str:
    year = now_ist().year
    return f"INSP-{year}-{next_sequence(db, f'inspection_{year}'):04d}"


def build_job_document(
    db: Database,
    transcript: str,
    source: str,
    *,
    parsed: Optional[ParseResult] = None,
    parts: Optional[list[dict]] = None,
    customer_name: Optional[str] = None,
    customer_phone: Optional[str] = None,
    bike_model: Optional[str] = None,
    inspection_id: Optional[str] = None,
) -> dict:
    """Parse the transcript (if needed), price it and return a ready-to-insert job card."""
    parts = parts if parts is not None else load_parts(db)
    parsed = parsed or parse_transcript(transcript, parts)
    items = items_from_parse(parsed, parts)
    stamp = now_ist_iso()
    name = (customer_name or "").strip() or parsed.customer_name or "Walk-in Customer"
    job: dict[str, Any] = {
        "job_card_number": "",
        "source": source,
        "inspection_id": inspection_id,
        "bike_model": (bike_model or "").strip() or parsed.bike_model or "Unknown Bike",
        "registration_number": parsed.registration_number or "UNKNOWN",
        "customer_name": name,
        "customer_phone": (customer_phone or "").strip() or parsed.customer_phone or "",
        "raw_transcript": parsed.transcript,
        "reported_issues": list(parsed.reported_issues),
        "line_items": items,
        "labour_charges": 0,
        "additional_charges": 0,
        "estimated_total": 0,
        "approved_total": 0,
        "final_cost": None,
        "status": "Waiting Approval",
        "approval_status": "Pending",
        "customer_notes": "",
        "customer_remark": "",
        "customer_portal_token": new_item_id() + new_item_id()[:4],
        "whatsapp_status": "Not Sent",
        "whatsapp_messages": [],
        "revision_history": [],
        "assigned_mechanic_id": None,
        "assigned_mechanic_name": None,
        "repair_stage": None,
        "version": 1,
        "created_at": stamp,
        "updated_at": stamp,
        "completed_at": None,
    }
    return recalc_totals(job)


def insert_job_card(db: Database, job: dict) -> dict:
    """Insert with an atomic GB-YYYY-XXXX number (retries if the counter ever collides)."""
    last_error: Exception | None = None
    for _ in range(5):
        job["job_card_number"] = next_job_card_number(db)
        try:
            res = db.job_cards.insert_one(job)
            job["_id"] = res.inserted_id
            return job
        except DuplicateKeyError as exc:  # counter behind existing data: just take the next number
            last_error = exc
            job.pop("_id", None)
    raise RuntimeError(f"Could not allocate a unique job card number: {last_error}")


def save_job(db: Database, job: dict) -> dict:
    """Recalculate, bump version/updated_at and persist the whole job card."""
    recalc_totals(job)
    job["version"] = int(job.get("version", 1)) + 1
    job["updated_at"] = now_ist_iso()
    db.job_cards.replace_one({"_id": job["_id"]}, job)
    return job


# --------------------------------------------------------------------------- inspection findings
def build_findings(parsed: ParseResult, parts: list[dict], transcript: str) -> list[dict]:
    """Structured showroom inspection findings from a parsed test-ride note."""
    by_code = {p["part_code"]: p for p in parts}
    norm = parsed.transcript.lower()
    rows: list[tuple[int, dict]] = []
    for hit in parsed.diag_hits:
        label, _component, severity, action = DIAGNOSTIC_RULES[hit.key]
        rows.append((hit.start, {
            "component": diagnostic_context(norm, hit),
            "reported_problem": hit.phrase,
            "classification": "Needs Inspection",
            "severity": severity,
            "suggested_action": action,
        }))
    for hit in parsed.part_hits:
        part = by_code[hit.key]
        rows.append((hit.start, {
            "component": part["name"],
            "reported_problem": hit.phrase,
            "classification": "Reported Problem - Part Likely Needed",
            "severity": PART_SEVERITY.get(hit.key, "Medium"),
            "suggested_action": f"Verify condition, then replace/repair {part['name']} "
                                f"(catalogue price {format_inr(part['price'])}).",
        }))
    rows.sort(key=lambda r: r[0])
    findings = [r[1] for r in rows]
    if not findings:
        findings.append({
            "component": "General",
            "reported_problem": transcript.strip()[:120],
            "classification": "Observation",
            "severity": "Low",
            "suggested_action": "Run a general inspection and record findings.",
        })
    return findings
