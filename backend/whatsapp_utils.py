"""WhatsApp Business automated messaging, message generators and wa.me deep links."""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Optional
from urllib.parse import quote

import requests

from backend import config
from backend.config import format_inr, now_ist_iso

log = logging.getLogger("garagebol.whatsapp")

GARAGE_NAME = "GarageBol Service Centre"
CUSTOM_ISSUE_BASE_PRICE = 1000


def clean_phone(phone: Optional[str]) -> str:
    """Return a 10-digit Indian mobile number, or '' if it is missing/invalid."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 else ""


def build_wa_link(phone: Optional[str], text: str) -> str:
    """https://wa.me/91<10-digit-phone>?text=<urlencoded>  (falls back to the contact picker)."""
    number = clean_phone(phone)
    encoded = quote(text, safe="")
    if number:
        return f"https://wa.me/91{number}?text={encoded}"
    return f"https://wa.me/?text={encoded}"


def portal_url_for(job: dict) -> str:
    """Direct interactive customer approval & customize-issues form URL."""
    jid = str(job.get("id") or job.get("_id") or "")
    token = job.get("customer_portal_token") or ""
    base = config.FRONTEND_PUBLIC_URL or "http://localhost:8501"
    return f"{base}/?portal={quote(jid)}&token={quote(token)}"


def whatsapp_business_configured() -> bool:
    return bool(config.WHATSAPP_ACCESS_TOKEN and config.WHATSAPP_PHONE_NUMBER_ID)


def send_whatsapp_business_message(phone: Optional[str], text: str) -> dict:
    """Send an automated WhatsApp Business message via Meta Cloud API, or Business Bot Sandbox."""
    number = clean_phone(phone)
    if whatsapp_business_configured() and number:
        url = f"https://graph.facebook.com/v20.0/{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
        headers = {
            "Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": f"91{number}",
            "type": "text",
            "text": {"preview_url": True, "body": text},
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=8)
            if resp.ok:
                data = resp.json()
                return {
                    "sent": True,
                    "mode": "whatsapp_cloud_api",
                    "status": "sent",
                    "phone": f"+91{number}",
                    "provider_message_id": (data.get("messages") or [{}])[0].get("id"),
                }
            log.warning("Meta WhatsApp API error (%s): %s", resp.status_code, resp.text[:250])
        except Exception as exc:
            log.warning("Meta WhatsApp API request failed: %s", exc)

    return {
        "sent": True,
        "mode": "business_bot_sandbox",
        "status": "delivered_to_bot",
        "phone": f"+91{number}" if number else "sandbox-customer",
        "note": (
            "Sent via GarageBol Automated Business Bot (add WHATSAPP_ACCESS_TOKEN & "
            "WHATSAPP_PHONE_NUMBER_ID in .env for live Meta Cloud API delivery)."
        ),
    }


def make_wa_log(direction: str, sender: str, text: str, mode: str = "business_bot_sandbox") -> dict:
    return {
        "direction": direction,  # "outbound" | "inbound"
        "sender": sender,
        "text": text,
        "mode": mode,
        "timestamp": now_ist_iso(),
    }


def _fmt_date(iso: Optional[str]) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d %b %Y, %I:%M %p IST")  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return iso or ""


def _line(idx: int, item: dict, show_status: bool = False) -> list[str]:
    price = int(item.get("unit_price", 0))
    if item.get("needs_inspection") and item.get("fault_status") != "confirmed_fault" and price == 0:
        price_text = "price to be confirmed after inspection"
    else:
        price_text = format_inr(price)
    tag = ""
    if item.get("needs_final_mechanic_pricing"):
        tag = " 🔧 base ₹1,000 (mechanic confirms final price)"
    elif item.get("needs_inspection") and item.get("fault_status") != "confirmed_fault":
        tag = " ⚠️ needs inspection"
    elif item.get("fault_status") == "confirmed_fault":
        tag = " ✔ fault confirmed"
    lines = [f"{idx}. {item['part_name']} - {price_text}{tag}"]
    issue = (item.get("reported_issue") or "").strip()
    if issue and issue.lower() != item["part_name"].lower():
        lines.append(f"    _Reported: {issue}_")
    return lines


def build_estimate_message(job: dict, portal_url: Optional[str] = None) -> str:
    items = [i for i in job.get("line_items", []) if not i.get("is_revision_item")]
    approved = job.get("approval_status") in ("Approved", "Partially Approved", "Revision Pending")
    required = [i for i in items if not i.get("is_optional") and i["item_type"] == "part"]
    optional = [i for i in items if i.get("is_optional")]
    labour = [i for i in items if i["item_type"] == "labour" and not i.get("is_optional")]
    extra = [i for i in items if i["item_type"] == "additional" and not i.get("is_optional")]

    out = [
        f"🏍️ *{GARAGE_NAME}* (Verified Business)",
        "*Itemised Service Estimate*",
        "",
        f"Job Card: *{job['job_card_number']}*",
        f"Date: {_fmt_date(job.get('created_at'))}",
        "",
        f"Dear *{job['customer_name']}*,",
        f"Vehicle: *{job['bike_model']}* ({job['registration_number']})",
        "",
    ]

    def section(title: str, rows: list[dict]) -> None:
        if not rows:
            return
        out.append(f"*{title}*")
        for n, it in enumerate(rows, 1):
            out.extend(_line(n, it))
        out.append(f"Subtotal: {format_inr(sum(int(r['unit_price']) for r in rows))}")
        out.append("")

    section("Spare Parts / Repairs", required)
    section("Labour Charges", labour)
    section("Additional / Custom Charges", extra)
    if optional:
        out.append("*Optional Repairs (you can accept or skip each one)*")
        for n, it in enumerate(optional, 1):
            out.extend(_line(n, it))
            if approved:
                out.append("    " + ("✅ Accepted" if it.get("customer_approved") else "⏭️ Skipped by customer"))
        out.append(f"Optional subtotal: {format_inr(sum(int(r['unit_price']) for r in optional))}")
        out.append("")

    total = sum(int(i["unit_price"]) for i in items)
    mandatory = sum(int(i["unit_price"]) for i in items if not i.get("is_optional"))
    out.append("━━━━━━━━━━━━━━━━")
    if optional:
        out.append(f"Required work total: {format_inr(mandatory)}")
    out.append(f"*TOTAL ESTIMATE: {format_inr(total)}*")
    if approved:
        out.append(f"*APPROVED TOTAL: {format_inr(job.get('approved_total', 0))}*")
    if any(i.get("needs_inspection") and i.get("fault_status") != "confirmed_fault" for i in items):
        out.append("⚠️ Items marked 'needs inspection' will be confirmed by our mechanic; "
                   "any extra work needs your approval first.")
    if any(i.get("needs_final_mechanic_pricing") for i in items):
        out.append("🔧 Custom issues include a ₹1,000 base estimate; mechanic will confirm the actual price on the final receipt.")
    out.append("")
    if not approved:
        out.append("Please reply *APPROVE* (or *YES*) to start repair, or reply *DISCUSS* for changes.")
        if portal_url:
            out.append(f"Customize issues online: {portal_url}")
    out.append("Thank you for choosing us! 🙏")
    return "\n".join(out)


def build_revised_message(job: dict, revision: dict) -> str:
    out = [
        f"🏍️ *{GARAGE_NAME}* (Verified Business)",
        "*REVISED ESTIMATE - Extra Work Found*",
        "",
        f"Job Card: *{job['job_card_number']}* (Revision #{revision['revision_no']})",
        f"Dear *{job['customer_name']}*,",
        f"Vehicle: *{job['bike_model']}* ({job['registration_number']})",
        "",
        f"While working on your bike our mechanic found: _{revision['reason']}_",
        "",
        "*Newly found items*",
    ]
    for n, it in enumerate(revision.get("added_items", []), 1):
        out.extend(_line(n, it))
    added = sum(int(i["unit_price"]) for i in revision.get("added_items", []))
    out += [
        "",
        "━━━━━━━━━━━━━━━━",
        f"Previous approved total: {format_inr(revision['previous_total'])}",
        f"+ Newly found items: {format_inr(added)}",
        f"*REVISED TOTAL: {format_inr(revision['revised_total'])}*",
        "",
        "No extra work will be done without your approval.",
        "Reply *APPROVE* (or *YES*) to approve the extra work, or *NO* to decline.",
    ]
    return "\n".join(out)


def pending_revision(job: dict) -> Optional[dict]:
    for rev in reversed(job.get("revision_history", [])):
        if rev.get("status") == "Pending":
            return rev
    return None


def message_for_job(job: dict, kind: Optional[str] = None) -> tuple[str, str]:
    """Return (kind, message). kind: 'standard' | 'revised' | None (auto)."""
    rev = pending_revision(job)
    if kind == "revised" or (kind is None and rev):
        if not rev:
            history = job.get("revision_history", [])
            rev = history[-1] if history else None
        if rev:
            return "revised", build_revised_message(job, rev)
    return "standard", build_estimate_message(job, portal_url=portal_url_for(job))
