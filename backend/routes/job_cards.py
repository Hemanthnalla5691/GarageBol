"""Job card lifecycle endpoints (voice parse -> estimate -> WhatsApp Business -> approval -> ramp -> delivery)."""
from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from backend import config
from backend.config import format_inr, now_ist_iso
from backend.database import get_db
from backend.models import (
    AssignRequest,
    CustomerAction,
    CustomerCustomizeRequest,
    EstimateUpdate,
    FaultUpdate,
    FinalItemPricesRequest,
    RevisedEstimateAction,
    RevisedEstimateRequest,
    StatusUpdate,
    VoiceParseRequest,
    WhatsAppReplyRequest,
    new_item_id,
    serialize,
    to_object_id,
)
from backend.nlp_parser import normalize_reg, parse_transcript
from backend.pricing_engine import (
    APPROVED_STATES,
    build_job_document,
    insert_job_card,
    items_from_parse,
    load_parts,
    make_item,
    recalc_totals,
    save_job,
)
from backend.whatsapp_utils import (
    CUSTOM_ISSUE_BASE_PRICE,
    GARAGE_NAME,
    build_wa_link,
    clean_phone,
    make_wa_log,
    message_for_job,
    pending_revision,
    portal_url_for,
    send_whatsapp_business_message,
    whatsapp_business_configured,
)

router = APIRouter(tags=["job-cards"])


# --------------------------------------------------------------------------- helpers
def _get_job(job_id: str) -> dict:
    job = get_db().job_cards.find_one({"_id": to_object_id(job_id, "job card id")})
    if not job:
        raise HTTPException(status_code=404, detail="Job card not found")
    return job


def _bad(msg: str) -> HTTPException:
    return HTTPException(status_code=400, detail=msg)


def _find_item(job: dict, item_id: str) -> dict:
    for it in job["line_items"]:
        if it["item_id"] == item_id:
            return it
    raise HTTPException(status_code=404, detail=f"Line item {item_id!r} not found on this job card")


def _append_wa(job: dict, entry: dict) -> None:
    msgs = job.setdefault("whatsapp_messages", [])
    msgs.append(entry)


def _process_customer_reply(db, job: dict, raw_text: str) -> dict:
    """Process an inbound WhatsApp reply ('APPROVE', 'DISCUSS', 'NO', ...) automatically."""
    text = (raw_text or "").strip()
    upper = text.upper()
    _append_wa(job, make_wa_log("inbound", job.get("customer_name") or "Customer", text))

    rev = pending_revision(job)
    is_approve = bool(re.search(r"\b(APPROVE|APPROVED|YES|OK|OKAY|CONFIRM|START|AGREE)\b", upper))
    is_discuss = bool(re.search(r"\b(DISCUSS|CHANGE|CHANGES|CUSTOMIZE|MODIFY|EDIT|TALK)\b", upper))
    is_decline = bool(re.search(r"\b(NO|REJECT|DECLINE|CANCEL|STOP)\b", upper))

    if rev:
        if is_approve:
            restore = rev.get("previous_approval_status") or "Approved"
            if restore not in APPROVED_STATES:
                restore = "Approved"
            for it in rev["added_items"]:
                it["customer_approved"] = True
                job["line_items"].append(it)
            rev["status"] = "Approved"
            rev["resolved_at"] = now_ist_iso()
            rev["customer_remark"] = f"WhatsApp reply: {text}"
            job["approval_status"] = restore
            recalc_totals(job)
            reply_txt = (
                f"✅ Thank you! Revision #{rev['revision_no']} for Job Card *{job['job_card_number']}* "
                f"is *APPROVED*. Updated total: *{format_inr(job['approved_total'])}*. "
                f"Our mechanic is proceeding with the work."
            )
            job["whatsapp_status"] = "Revision Approved"
        else:
            restore = rev.get("previous_approval_status") or "Approved"
            if restore not in APPROVED_STATES:
                restore = "Approved"
            rev["status"] = "Declined"
            rev["resolved_at"] = now_ist_iso()
            rev["customer_remark"] = f"WhatsApp reply: {text}"
            job["approval_status"] = restore
            recalc_totals(job)
            reply_txt = (
                f"👍 Understood. Extra items in Revision #{rev['revision_no']} were declined. "
                f"Total remains *{format_inr(job['approved_total'])}*."
            )
            job["whatsapp_status"] = "Revision Declined"
        delivery = send_whatsapp_business_message(job.get("customer_phone"), reply_txt)
        _append_wa(job, make_wa_log("outbound", "GarageBol Business", reply_txt, delivery["mode"]))
        save_job(db, job)
        return {"job": serialize(job), "delivery": delivery, "auto_reply": reply_txt, "intent": "revision"}

    if is_approve and job["status"] == "Waiting Approval":
        for it in job["line_items"]:
            if it.get("is_optional"):
                it["customer_approved"] = True if it.get("customer_approved", True) else False
            else:
                it["customer_approved"] = True
        if not any(i["customer_approved"] for i in job["line_items"]):
            for it in job["line_items"]:
                it["customer_approved"] = True
        skipped = sum(1 for i in job["line_items"] if i.get("is_optional") and not i.get("customer_approved"))
        job["approval_status"] = "Partially Approved" if skipped else "Approved"
        job["customer_remark"] = f"Approved via WhatsApp: {text}"
        recalc_totals(job)
        job["whatsapp_status"] = "Approved via WhatsApp"
        reply_txt = (
            f"✅ Thank you *{job['customer_name']}*! Your estimate for *{job['bike_model']}* "
            f"({job['registration_number']}) · Job Card *{job['job_card_number']}* is *APPROVED* "
            f"for *{format_inr(job['approved_total'])}*.\n"
            f"Your job card has been sent to our *Mechanic Assignment* queue and work will begin shortly! 🔧"
        )
        intent = "approve"
    elif is_discuss and job["status"] == "Waiting Approval":
        job["whatsapp_status"] = "Discuss Form Sent"
        job["customer_remark"] = f"Customer replied DISCUSS ({text}) - customize form sent."
        purl = portal_url_for(job)
        reply_txt = (
            f"📝 Sure *{job['customer_name']}*! Please open this quick form to customize your issues "
            f"for Job Card *{job['job_card_number']}*:\n{purl}\n\n"
            f"• Uncheck optional items or pick additional issues\n"
            f"• Any new issue not listed can be added (base estimate {format_inr(CUSTOM_ISSUE_BASE_PRICE)}; "
            f"mechanic updates the exact price at final receipt)\n"
            f"Once submitted, we will send your updated estimate right back here!"
        )
        intent = "discuss"
    elif is_decline and job["status"] == "Waiting Approval":
        for it in job["line_items"]:
            it["customer_approved"] = False
        job["approval_status"] = "Rejected"
        job["customer_remark"] = f"WhatsApp reply: {text}"
        job["whatsapp_status"] = "Declined"
        purl = portal_url_for(job)
        reply_txt = (
            f"We have paused work on Job Card *{job['job_card_number']}* as requested. "
            f"If you'd like to customize the issues, use: {purl} or call our service advisor."
        )
        intent = "reject"
    else:
        purl = portal_url_for(job)
        reply_txt = (
            f"Thanks for messaging *{GARAGE_NAME}* "
            f"about *{job['job_card_number']}*.\n"
            f"Reply *APPROVE* to start repair or *DISCUSS* for the customize form:\n{purl}"
        )
        intent = "help"

    delivery = send_whatsapp_business_message(job.get("customer_phone"), reply_txt)
    _append_wa(job, make_wa_log("outbound", "GarageBol Business", reply_txt, delivery["mode"]))
    save_job(db, job)
    return {"job": serialize(job), "delivery": delivery, "auto_reply": reply_txt, "intent": intent}


# --------------------------------------------------------------------------- create / preview from voice
@router.post("/api/voice/preview")
def preview_voice(body: VoiceParseRequest):
    """Run the NLU parser without persisting to MongoDB (used for live preview in the UI)."""
    db = get_db()
    parts = load_parts(db)
    parsed = parse_transcript(body.transcript, parts)
    items = items_from_parse(parsed, parts)
    est_total = sum(int(i["unit_price"]) for i in items)
    return {
        "transcript": parsed.transcript,
        "customer_name": (body.customer_name or "").strip() or parsed.customer_name,
        "customer_phone": (body.customer_phone or "").strip() or parsed.customer_phone,
        "bike_model": parsed.bike_model or "Unknown Bike",
        "registration_number": parsed.registration_number or "UNKNOWN",
        "reported_issues": parsed.reported_issues,
        "full_service": parsed.full_service,
        "estimated_total": est_total,
        "parser_engine": parsed.parser_engine,
        "line_items": items,
    }


@router.post("/api/voice/parse", status_code=201)
def parse_voice(body: VoiceParseRequest):
    """Parse a voice / sample transcript, price it from MongoDB spare_parts and save the job card."""
    db = get_db()
    job = build_job_document(
        db,
        body.transcript,
        body.source,
        customer_name=body.customer_name,
        customer_phone=body.customer_phone,
    )
    insert_job_card(db, job)
    return serialize(job)


# --------------------------------------------------------------------------- read
@router.get("/api/job-cards")
def list_job_cards(
    status: Optional[str] = None,
    mechanic_id: Optional[str] = None,
    approval_status: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(200, ge=1, le=1000),
):
    query: dict = {}
    if status:
        query["status"] = status
    if mechanic_id:
        query["assigned_mechanic_id"] = mechanic_id
    if approval_status:
        query["approval_status"] = approval_status
    if search and search.strip():
        rx = {"$regex": re.escape(search.strip()), "$options": "i"}
        query["$or"] = [
            {"registration_number": rx},
            {"customer_name": rx},
            {"job_card_number": rx},
            {"bike_model": rx},
        ]
    docs = get_db().job_cards.find(query).sort("created_at", -1).limit(limit)
    return serialize(list(docs))


@router.get("/api/job-cards/{job_id}")
def get_job_card(job_id: str):
    return serialize(_get_job(job_id))


# --------------------------------------------------------------------------- estimate editing
@router.put("/api/job-cards/{job_id}/estimate")
def update_estimate(job_id: str, body: EstimateUpdate):
    """Replace line items (quick prices, confirmed-fault toggles, optional flags, extra charges)."""
    db = get_db()
    job = _get_job(job_id)
    if job["status"] != "Waiting Approval":
        raise _bad("The estimate can only be edited while the job is 'Waiting Approval'. "
                   "Use a revised estimate for extra work found on the ramp.")

    items: list[dict] = []
    seen: set[str] = set()
    for raw in body.line_items:
        data = raw.model_dump()
        iid = data.get("item_id") or new_item_id()
        if iid in seen:
            iid = new_item_id()
        seen.add(iid)
        item = make_item(
            item_id=iid,
            part_name=data["part_name"].strip(),
            unit_price=data["unit_price"],
            reported_issue=data["reported_issue"].strip(),
            item_type=data["item_type"],
            fault_status=data["fault_status"],
            needs_inspection=data["needs_inspection"],
            is_optional=data["is_optional"],
            is_custom_customer_issue=data.get("is_custom_customer_issue", False),
            needs_final_mechanic_pricing=data.get("needs_final_mechanic_pricing", False),
            part_code=data.get("part_code"),
        )
        if item["needs_inspection"] and item["fault_status"] == "reported_only":
            item["fault_status"] = "needs_inspection"
        if not item["needs_inspection"] and item["fault_status"] == "needs_inspection":
            item["fault_status"] = "reported_only"
        items.append(item)

    if body.labour_charges is not None:
        labour = [i for i in items if i["item_type"] == "labour"]
        if labour:
            others = sum(i["unit_price"] for i in labour[1:])
            labour[0]["unit_price"] = max(0, body.labour_charges - others)
        else:
            items.append(make_item(part_name="Labour Charges", unit_price=body.labour_charges,
                                   reported_issue="Labour", item_type="labour"))

    job["line_items"] = items
    for field in ("customer_name", "customer_phone", "bike_model", "customer_notes"):
        value = getattr(body, field)
        if value is not None:
            job[field] = value.strip() if isinstance(value, str) else value
    if body.customer_name is not None and not job["customer_name"]:
        job["customer_name"] = "Walk-in Customer"
    if body.registration_number is not None and body.registration_number.strip():
        job["registration_number"] = normalize_reg(body.registration_number)

    job["approval_status"] = "Pending"
    job["final_cost"] = None
    job["reported_issues"] = [i["reported_issue"] for i in items if i["reported_issue"]]
    save_job(db, job)
    return serialize(job)


@router.patch("/api/job-cards/{job_id}/fault")
def toggle_fault(job_id: str, body: FaultUpdate):
    """Advisor / mechanic ticks (or un-ticks) 'Confirmed Mechanical Fault' on one item."""
    db = get_db()
    job = _get_job(job_id)
    if job["status"] == "Delivered":
        raise _bad("This job card is already delivered.")
    item = _find_item(job, body.item_id)
    if body.confirmed:
        item["fault_status"] = "confirmed_fault"
    else:
        item["fault_status"] = "needs_inspection" if item.get("needs_inspection") else "reported_only"
    if job["status"] == "Ready for Delivery":
        approved = [i for i in job["line_items"] if i.get("customer_approved")]
        has_confirmed = any(i["item_type"] != "labour" and i.get("fault_status") == "confirmed_fault" for i in approved)
        if has_confirmed:
            job["final_cost"] = sum(
                int(i["unit_price"]) for i in approved
                if i["item_type"] == "labour" or i.get("fault_status") == "confirmed_fault"
            )
        else:
            job["final_cost"] = int(job.get("approved_total", 0))
    save_job(db, job)
    return serialize(job)


# --------------------------------------------------------------------------- whatsapp business automation
@router.get("/api/job-cards/{job_id}/whatsapp-preview")
def whatsapp_preview(job_id: str, kind: Optional[str] = Query(None, pattern="^(standard|revised)$")):
    job = _get_job(job_id)
    used_kind, message = message_for_job(job, kind)
    phone = clean_phone(job.get("customer_phone"))
    return {
        "kind": used_kind,
        "message": message,
        "wa_url": build_wa_link(phone, message),
        "portal_url": portal_url_for(job),
        "phone": phone,
        "phone_valid": bool(phone),
        "job_card_number": job["job_card_number"],
        "whatsapp_status": job.get("whatsapp_status", "Not Sent"),
        "whatsapp_messages": job.get("whatsapp_messages", []),
        "business_api_configured": whatsapp_business_configured(),
        "total": job["estimated_total"] if used_kind == "standard" else (
            (pending_revision(job) or job["revision_history"][-1])["revised_total"]
        ),
    }


@router.post("/api/job-cards/{job_id}/whatsapp-send")
def whatsapp_send(job_id: str, kind: Optional[str] = Query(None, pattern="^(standard|revised)$")):
    """Send the itemised estimate via WhatsApp Business Cloud API (or Business Bot Sandbox)."""
    db = get_db()
    job = _get_job(job_id)
    used_kind, message = message_for_job(job, kind)
    delivery = send_whatsapp_business_message(job.get("customer_phone"), message)
    _append_wa(job, make_wa_log("outbound", "GarageBol Business", message, delivery["mode"]))
    job["whatsapp_status"] = "Revised Estimate Sent" if used_kind == "revised" else "Estimate Sent"
    save_job(db, job)
    return {
        "job": serialize(job),
        "delivery": delivery,
        "kind": used_kind,
        "message": message,
        "portal_url": portal_url_for(job),
    }


@router.post("/api/job-cards/{job_id}/whatsapp-reply")
def whatsapp_reply(job_id: str, body: WhatsAppReplyRequest):
    """Handle customer reply ('APPROVE', 'DISCUSS', 'NO') and trigger automated Business response."""
    db = get_db()
    job = _get_job(job_id)
    return _process_customer_reply(db, job, body.message)


@router.post("/api/job-cards/{job_id}/customer-customize")
def customer_customize(job_id: str, body: CustomerCustomizeRequest):
    """Customer Customize / Discuss form: update items, add catalogue or custom ₹1,000 issues, resend estimate."""
    db = get_db()
    job = _get_job(job_id)
    if job["status"] != "Waiting Approval":
        raise _bad(f"Job card can only be customized while 'Waiting Approval' (current status: '{job['status']}').")

    parts = load_parts(db)
    parts_by_code = {p["part_code"]: p for p in parts}
    keep_set = set(body.keep_item_ids)

    updated_items: list[dict] = []
    existing_codes: set[str] = set()
    for it in job["line_items"]:
        if it.get("part_code"):
            existing_codes.add(it["part_code"])
        if it["item_type"] == "labour" or not it.get("is_optional"):
            # Required items stay in; customer can only drop optional items unless keep_set is explicitly used
            if not keep_set or it["item_id"] in keep_set or it["item_type"] == "labour":
                updated_items.append(it)
            elif not it.get("is_optional"):
                updated_items.append(it)
        else:
            if not keep_set or it["item_id"] in keep_set:
                it["customer_approved"] = True
                updated_items.append(it)

    added_labels: list[str] = []
    for code in body.added_part_codes:
        part = parts_by_code.get(code)
        if not part or code in existing_codes:
            continue
        existing_codes.add(code)
        new_it = make_item(
            part_name=part["name"],
            unit_price=part["price"],
            reported_issue="Added by customer in Discuss form",
            item_type="labour" if part.get("category") == "labour" else "part",
            fault_status="reported_only",
            is_optional=bool(part.get("is_optional_default")),
            customer_approved=True,
            part_code=part["part_code"],
        )
        updated_items.append(new_it)
        added_labels.append(f"{part['name']} ({format_inr(part['price'])})")

    for raw_issue in body.custom_issues:
        issue = raw_issue.strip()
        if not issue:
            continue
        new_it = make_item(
            part_name=issue[:120],
            unit_price=CUSTOM_ISSUE_BASE_PRICE,
            reported_issue="Custom customer issue (base ₹1,000 - mechanic confirms actual price)",
            item_type="additional",
            fault_status="needs_inspection",
            needs_inspection=True,
            is_optional=False,
            customer_approved=True,
            is_custom_customer_issue=True,
            needs_final_mechanic_pricing=True,
        )
        updated_items.append(new_it)
        added_labels.append(f"{issue} (Base {format_inr(CUSTOM_ISSUE_BASE_PRICE)})")

    if not updated_items:
        raise _bad("At least one service item is required on the job card.")

    job["line_items"] = updated_items
    job["reported_issues"] = [i["reported_issue"] or i["part_name"] for i in updated_items if i["item_type"] != "labour"]
    job["final_cost"] = None
    recalc_totals(job)

    if body.auto_approve:
        for it in job["line_items"]:
            it["customer_approved"] = True
        job["approval_status"] = "Approved"
        job["customer_remark"] = (body.remark.strip() or "Customized & approved by customer").strip()
        recalc_totals(job)
        job["whatsapp_status"] = "Approved after Customization"
        summary_msg = (
            f"✅ Updated Job Card *{job['job_card_number']}* customized & *APPROVED*!\n"
            f"New Total: *{format_inr(job['approved_total'])}*"
            + (f"\nAdded: {', '.join(added_labels)}" if added_labels else "")
            + "\nSent to *Mechanic Assignment* queue. 🔧"
        )
    else:
        job["approval_status"] = "Pending"
        job["customer_remark"] = (body.remark.strip() or "Customized by customer via Discuss form").strip()
        job["whatsapp_status"] = "Updated Estimate Sent"
        _, summary_msg = message_for_job(job, "standard")

    delivery = send_whatsapp_business_message(job.get("customer_phone"), summary_msg)
    _append_wa(job, make_wa_log("outbound", "GarageBol Business", summary_msg, delivery["mode"]))
    save_job(db, job)
    return {"job": serialize(job), "delivery": delivery, "message": summary_msg}


@router.get("/api/whatsapp/webhook")
def whatsapp_webhook_verify(request: Request):
    """Meta WhatsApp Business Cloud API webhook verification handshake."""
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")
    if mode == "subscribe" and token == config.WHATSAPP_VERIFY_TOKEN and challenge:
        return PlainTextResponse(content=challenge, status_code=200)
    raise HTTPException(status_code=403, detail="Webhook verification failed")


@router.post("/api/whatsapp/webhook")
async def whatsapp_webhook_inbound(request: Request):
    """Receive inbound customer replies from Meta WhatsApp Cloud API webhook."""
    payload = await request.json()
    db = get_db()
    processed = 0
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                sender = clean_phone(msg.get("from"))
                text = (msg.get("text") or {}).get("body") or ""
                if not sender or not text:
                    continue
                job = db.job_cards.find_one(
                    {"customer_phone": sender, "status": {"$in": ["Waiting Approval", "On Ramp"]}},
                    sort=[("created_at", -1)],
                )
                if job:
                    _process_customer_reply(db, job, text)
                    processed += 1
    return {"status": "ok", "processed": processed}


# --------------------------------------------------------------------------- customer approval
@router.post("/api/job-cards/{job_id}/customer-action")
def customer_action(job_id: str, body: CustomerAction):
    db = get_db()
    job = _get_job(job_id)
    if job["status"] != "Waiting Approval":
        raise _bad(f"Customer approval is only possible while 'Waiting Approval' (status is '{job['status']}').")

    items = job["line_items"]
    if body.action == "reject":
        for it in items:
            it["customer_approved"] = False
        job["approval_status"] = "Rejected"
        job["customer_remark"] = body.remark.strip() or "Customer asked to discuss the estimate."
        save_job(db, job)
        return serialize(job)

    unknown = set(body.optional_selection) - {i["item_id"] for i in items}
    if unknown:
        raise _bad(f"Unknown item ids in optional_selection: {sorted(unknown)}")
    skipped = 0
    for it in items:
        if it.get("is_optional"):
            it["customer_approved"] = bool(body.optional_selection.get(it["item_id"], True))
            skipped += 0 if it["customer_approved"] else 1
        else:
            it["customer_approved"] = True
    if not any(i["customer_approved"] for i in items):
        raise _bad("Nothing selected: approve at least one repair item.")
    job["approval_status"] = "Partially Approved" if skipped else "Approved"
    job["customer_remark"] = body.remark.strip()
    save_job(db, job)
    return serialize(job)


# --------------------------------------------------------------------------- revised estimate (mid-repair)
@router.post("/api/job-cards/{job_id}/revised-estimate", status_code=201)
def create_revised_estimate(job_id: str, body: RevisedEstimateRequest):
    db = get_db()
    job = _get_job(job_id)
    if job["status"] != "On Ramp":
        raise _bad("A revised estimate can only be raised while the vehicle is 'On Ramp'.")
    if pending_revision(job):
        raise _bad("A revised estimate is already waiting for customer approval.")

    added = [
        make_item(
            part_name=i.part_name.strip(),
            unit_price=i.unit_price,
            reported_issue=(i.reported_issue or body.reason).strip(),
            item_type=i.item_type,
            fault_status="confirmed_fault",
            is_revision_item=True,
        )
        for i in body.items
    ]
    previous = int(job.get("approved_total", 0))
    revision = {
        "revision_no": len(job["revision_history"]) + 1,
        "reason": body.reason.strip(),
        "added_items": added,
        "previous_total": previous,
        "revised_total": previous + sum(i["unit_price"] for i in added),
        "status": "Pending",
        "previous_approval_status": job["approval_status"],
        "created_at": now_ist_iso(),
    }
    job["revision_history"].append(revision)
    job["approval_status"] = "Revision Pending"
    save_job(db, job)
    return serialize(job)


@router.post("/api/job-cards/{job_id}/revised-estimate/action")
def revised_estimate_action(job_id: str, body: RevisedEstimateAction):
    db = get_db()
    job = _get_job(job_id)
    revision = pending_revision(job)
    if not revision:
        raise _bad("There is no revised estimate waiting for approval.")
    restore = revision.get("previous_approval_status") or "Approved"
    if restore not in APPROVED_STATES:
        restore = "Approved"

    if body.action == "approve":
        for it in revision["added_items"]:
            it["customer_approved"] = True
            job["line_items"].append(it)
        revision["status"] = "Approved"
    else:
        revision["status"] = "Declined"
    revision["resolved_at"] = now_ist_iso()
    revision["customer_remark"] = body.remark.strip()
    job["approval_status"] = restore
    save_job(db, job)
    return serialize(job)


# --------------------------------------------------------------------------- mechanic final item pricing
@router.patch("/api/job-cards/{job_id}/final-prices")
def update_final_prices(job_id: str, body: FinalItemPricesRequest):
    """Allow mechanic to set actual prices on custom base-₹1,000 items before/at final receipt."""
    db = get_db()
    job = _get_job(job_id)
    if job["status"] == "Delivered":
        raise _bad("Cannot modify prices after the vehicle has been delivered.")

    items_by_id = {i["item_id"]: i for i in job["line_items"]}
    for iid, price in body.item_prices.items():
        if iid not in items_by_id:
            raise HTTPException(status_code=404, detail=f"Line item {iid!r} not found on this job card")
        if price < 0 or price > 1_000_000:
            raise _bad(f"Invalid price {price} for item {iid}")
        it = items_by_id[iid]
        it["unit_price"] = int(price)
        it["needs_final_mechanic_pricing"] = False
        if it["fault_status"] == "needs_inspection":
            it["fault_status"] = "confirmed_fault"

    recalc_totals(job)
    if job["status"] == "Ready for Delivery" or job.get("final_cost") is not None:
        job["final_cost"] = int(job["approved_total"])
    if body.remark.strip():
        job["mechanic_notes"] = body.remark.strip()
    save_job(db, job)
    return serialize(job)


# --------------------------------------------------------------------------- mechanic assignment
@router.post("/api/job-cards/{job_id}/assign")
def assign_mechanic(job_id: str, body: AssignRequest):
    db = get_db()
    job = _get_job(job_id)
    if job["approval_status"] not in APPROVED_STATES:
        raise _bad(
            f"Mechanic assignment is locked: the customer has not approved this estimate "
            f"(approval status: {job['approval_status']})."
        )
    if job["status"] not in ("Waiting Approval", "On Ramp"):
        raise _bad(f"Cannot assign a mechanic while the job is '{job['status']}'.")
    mech = db.mechanics.find_one({"_id": to_object_id(body.mechanic_id, "mechanic id")})
    if not mech or mech.get("is_active") is False:
        raise HTTPException(status_code=404, detail="Mechanic not found")
    job["assigned_mechanic_id"] = str(mech["_id"])
    job["assigned_mechanic_name"] = mech["name"]
    if job["status"] != "On Ramp":
        job["status"] = "On Ramp"
        job["repair_stage"] = "Assigned"
        job["assigned_at"] = now_ist_iso()
    save_job(db, job)
    return serialize(job)


# --------------------------------------------------------------------------- status updates
@router.patch("/api/job-cards/{job_id}/status")
def update_status(job_id: str, body: StatusUpdate):
    db = get_db()
    job = _get_job(job_id)
    current, target = job["status"], body.status

    if target == "On Ramp":
        if current == "On Ramp":
            job["repair_stage"] = "In Progress"
            job.setdefault("work_started_at", now_ist_iso())
        elif current == "Ready for Delivery":
            job["status"] = "On Ramp"
            job["repair_stage"] = "In Progress"
            job["completed_at"] = None
            job["final_cost"] = None
        else:
            raise _bad("Use the assign endpoint to move an approved job card onto the ramp.")
    elif target == "Ready for Delivery":
        if current != "On Ramp":
            raise _bad(f"Only a vehicle that is 'On Ramp' can be marked ready (status is '{current}').")
        if pending_revision(job):
            raise _bad("A revised estimate is waiting for customer approval. Resolve it before marking ready.")
        job["status"] = "Ready for Delivery"
        job["final_cost"] = body.final_cost if body.final_cost is not None else int(job["approved_total"])
        job["completed_at"] = now_ist_iso()
    elif target == "Delivered":
        if current != "Ready for Delivery":
            raise _bad(f"Only 'Ready for Delivery' vehicles can be delivered (status is '{current}').")
        job["status"] = "Delivered"
        job["delivered_at"] = now_ist_iso()
        if job.get("final_cost") is None:
            job["final_cost"] = int(job["approved_total"])
    elif target == "Waiting Approval":
        if current == "Delivered":
            raise _bad("A delivered vehicle cannot go back to Waiting Approval.")
        if current != "Waiting Approval":
            job["status"] = "Waiting Approval"
            job["approval_status"] = "Pending"
            job["assigned_mechanic_id"] = None
            job["assigned_mechanic_name"] = None
            job["repair_stage"] = None
            job["completed_at"] = None
            job["final_cost"] = None
            for it in job["line_items"]:
                it["customer_approved"] = False
    save_job(db, job)
    return serialize(job)
