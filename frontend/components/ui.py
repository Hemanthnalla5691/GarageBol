"""Small shared UI helpers for the GarageBol Streamlit views."""
from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any, Callable, Optional

import streamlit as st

from frontend.api_client import ApiError

PAGES: list[tuple[str, str]] = [
    ("dashboard", "🏠 Dashboard"),
    ("inspection", "🔍 Inspection"),
    ("estimate", "📋 Estimate"),
    ("mechanic", "🔧 Mechanic"),
    ("history", "📚 History"),
]

STATUS_KIND = {"Waiting Approval": "amber", "On Ramp": "blue", "Ready for Delivery": "green",
               "Delivered": "grey", "Rejected": "red"}
APPROVAL_KIND = {"Pending": "amber", "Approved": "green", "Partially Approved": "green",
                 "Rejected": "red", "Revision Pending": "amber"}


# ----------------------------------------------------------------------------- formatting
def inr(amount: Any) -> str:
    """Indian Rupee formatting with Indian digit grouping (₹1,230 / ₹1,23,456)."""
    try:
        n = int(round(float(amount or 0)))
    except (TypeError, ValueError):
        n = 0
    sign = "-" if n < 0 else ""
    digits = str(abs(n))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    return f"{sign}₹{digits}"


def esc(text: Any) -> str:
    return html.escape("" if text is None else str(text))


def fmt_ist(iso: Optional[str]) -> str:
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(iso).strftime("%d %b %Y, %I:%M %p IST")
    except ValueError:
        return str(iso)


def badge(text: str, kind: str = "grey") -> str:
    return f'<span class="gb-badge gb-badge-{kind}">{esc(text)}</span>'


def plate(reg: str) -> str:
    return f'<span class="gb-plate">{esc(reg)}</span>'


def status_badge(job: dict) -> str:
    return badge(job["status"], STATUS_KIND.get(job["status"], "grey"))


def approval_badge(job: dict) -> str:
    label = job["approval_status"]
    if label == "Rejected":
        label = "Rejected - Discuss"
    return badge(label, APPROVAL_KIND.get(job["approval_status"], "grey"))


def banner(kind: str, html_text: str) -> None:
    st.markdown(f'<div class="gb-banner gb-banner-{kind}">{html_text}</div>', unsafe_allow_html=True)


def is_approved(job: dict) -> bool:
    return job.get("approval_status") in ("Approved", "Partially Approved")


def job_label(job: dict) -> str:
    return f"{job['job_card_number']} · {job['bike_model']} · {job['registration_number']} · {job['status']}"


# ----------------------------------------------------------------------------- flash + calls
def flash(message: str, kind: str = "success") -> None:
    st.session_state.setdefault("_flash", []).append((kind, message))


def render_flash() -> None:
    for kind, message in st.session_state.pop("_flash", []):
        if kind == "error":
            st.error(message, icon="⚠️")
        elif kind == "warning":
            st.warning(message, icon="⚠️")
        else:
            st.toast(message, icon="✅")


def call(fn: Callable, *args: Any, **kwargs: Any) -> tuple[bool, Any]:
    """Call the API from page code; on failure show a clean red message instead of a traceback."""
    try:
        return True, fn(*args, **kwargs)
    except ApiError as exc:
        st.error(str(exc), icon="⚠️")
        return False, None


def cb_call(fn: Callable, *args: Any, **kwargs: Any) -> tuple[bool, Any]:
    """Call the API from a widget callback; failures become a flash message on the next render."""
    try:
        return True, fn(*args, **kwargs)
    except ApiError as exc:
        flash(str(exc), "error")
        return False, None


# ----------------------------------------------------------------------------- navigation
def goto(page: str, job_id: Optional[str] = None, **state: Any) -> None:
    """Button callback: switch page (and optionally the selected job card / sub-view)."""
    st.session_state["nav_page"] = page
    if job_id:
        st.session_state["selected_job_id"] = job_id
        st.session_state["estimate_job_select"] = job_id
    for key, value in state.items():
        st.session_state[key] = value


# ----------------------------------------------------------------------------- html blocks
def bill_table(job: dict, show_approval: bool = False) -> str:
    """Itemised bill as an HTML table (declined optional items are struck through)."""
    rows = []
    items = job.get("line_items", [])
    total = 0
    for it in items:
        skipped = show_approval and not it.get("customer_approved")
        price = int(it["unit_price"])
        if not skipped:
            total += price
        tags = []
        if it.get("is_revision_item"):
            tags.append(badge("Revised", "amber"))
        if it.get("is_custom_customer_issue"):
            tags.append(badge("Customer Custom", "blue"))
        if it.get("needs_final_mechanic_pricing"):
            tags.append(badge("Base ₹1,000 · Final TBC", "amber"))
        if it.get("is_optional"):
            tags.append(badge("Optional", "grey"))
        if it.get("fault_status") == "confirmed_fault":
            tags.append(badge("Confirmed fault", "green"))
        elif it.get("needs_inspection"):
            tags.append(badge("Needs inspection", "amber"))
        else:
            tags.append(badge("Reported problem", "grey"))
        if skipped:
            tags.append(badge("Skipped by customer", "red"))
        issue = f'<div class="gb-meta">Reported: {esc(it["reported_issue"])}</div>' if it.get("reported_issue") else ""
        cls = ' class="skipped"' if skipped else ""
        price_text = "TBC" if (price == 0 and it.get("needs_inspection")) else inr(price)
        rows.append(
            f'<tr><td><span{cls}><b>{esc(it["part_name"])}</b></span>{issue}'
            f'<div class="gb-row">{" ".join(tags)}</div></td>'
            f'<td class="num"><span{cls}>{price_text}</span></td></tr>'
        )
    label = "Approved total" if show_approval else "Estimated total"
    rows.append(f'<tr class="total"><td>{label}</td><td class="num">{inr(total)}</td></tr>')
    return (
        '<div class="gb-table-wrap"><table class="gb-bill"><thead><tr><th>Item</th>'
        '<th class="num">Price</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>"
    )


def whatsapp_bubble(message: str, who: str = "") -> str:
    text = esc(message)
    text = re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![A-Za-z0-9])_([^_\n]+)_(?![A-Za-z0-9])", r"<i>\1</i>", text)
    text = text.replace("\n", "<br>")
    head = f'<div class="wa-head">WhatsApp Business · {esc(who)}</div>' if who else ""
    return (
        f'<div class="wa-wrap">{head}<div class="wa-bubble">{text}'
        f'<div class="wa-time">automated ✓✓</div></div></div>'
    )


def whatsapp_thread(messages: list[dict], customer_name: str = "Customer") -> str:
    """Render an automated WhatsApp Business conversation thread."""
    if not messages:
        return ""
    parts = [f'<div class="wa-wrap"><div class="wa-head">🤖 WhatsApp Business Thread · {esc(customer_name)}</div>']
    for m in messages:
        body = esc(m.get("text", ""))
        body = re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", body)
        body = re.sub(r"(?<![A-Za-z0-9])_([^_\n]+)_(?![A-Za-z0-9])", r"<i>\1</i>", body)
        body = body.replace("\n", "<br>")
        cls = "wa-out" if m.get("direction") == "outbound" else "wa-in"
        who = m.get("sender") or ("GarageBol Business" if cls == "wa-out" else customer_name)
        ts = fmt_ist(m.get("timestamp"))
        parts.append(
            f'<div class="{cls}"><div style="font-size:12px;font-weight:700;color:#075E54;margin-bottom:3px">'
            f'{esc(who)}</div>{body}<div class="wa-time">{esc(ts)} ✓✓</div></div>'
        )
    parts.append("</div>")
    return "".join(parts)


def link_button(label: str, url: str, extra_class: str = "") -> str:
    return (
        f'<a class="gb-btn-link {extra_class}" href="{html.escape(url, quote=True)}" '
        f'target="_blank" rel="noopener noreferrer">{esc(label)}</a>'
    )
