"""Supervisor assignment + mechanic repair-tracking dashboard + final estimation receipt."""
from __future__ import annotations

import streamlit as st

from frontend import api_client as api
from frontend.components import ui

VIEWS = {"assign": "👷 Supervisor Assignment", "track": "🔧 Mechanic Dashboard"}


# ----------------------------------------------------------------------------- supervisor
def _assignment(jobs: list[dict], mechanics: list[dict]) -> None:
    waiting = [j for j in jobs if j["status"] == "Waiting Approval"]
    ready = [j for j in waiting if ui.is_approved(j)]
    blocked = [j for j in waiting if not ui.is_approved(j)]
    labels = {m["id"]: f"{m['name']} - {m['speciality']} · {m['active_jobs']} on ramp" for m in mechanics}
    ids = [m["id"] for m in mechanics]

    st.markdown("### ✅ Approved - Ready to Assign")
    if not ready:
        st.info("No customer-approved job cards are waiting for a mechanic.", icon="👷")
    for job in ready:
        jid = job["id"]
        with st.container(border=True):
            st.markdown('<span class="gb-green-marker"></span>', unsafe_allow_html=True)
            st.markdown(
                f'<div class="gb-card-title">🏍️ {ui.esc(job["bike_model"])} · {ui.plate(job["registration_number"])}</div>'
                f'<div class="gb-meta">{ui.esc(job["job_card_number"])} · 👤 {ui.esc(job["customer_name"])}</div>'
                f'<div class="gb-amount">{ui.inr(job["approved_total"])}<small>approved</small></div>'
                f'<div class="gb-row">{ui.approval_badge(job)}</div>', unsafe_allow_html=True)
            choice = st.selectbox("Choose mechanic", ids, key=f"assign_mech_{jid}", format_func=lambda i: labels[i])
            if st.button("Assign Mechanic & Move to Ramp", key=f"assign_btn_{jid}", type="primary"):
                ok, res = ui.call(api.assign_mechanic, jid, choice)
                if ok:
                    ui.flash(f"{res['job_card_number']} assigned to {res['assigned_mechanic_name']} · now On Ramp")
                    st.rerun()

    st.markdown("### 🚫 Locked - Waiting for Customer Approval")
    if not blocked:
        st.caption("Nothing is blocked.")
    for job in blocked:
        with st.container(border=True):
            st.markdown('<span class="gb-red-marker"></span>' if job["approval_status"] == "Rejected" else '<span class="gb-amber-marker"></span>',
                        unsafe_allow_html=True)
            st.markdown(
                f'<div class="gb-card-title">🏍️ {ui.esc(job["bike_model"])} · {ui.plate(job["registration_number"])}</div>'
                f'<div class="gb-meta">{ui.esc(job["job_card_number"])} · 👤 {ui.esc(job["customer_name"])} · '
                f'Estimate {ui.inr(job["estimated_total"])}</div><div class="gb-row">{ui.approval_badge(job)}</div>', unsafe_allow_html=True)
            ui.banner("red" if job["approval_status"] == "Rejected" else "amber",
                      "🔒 Mechanic assignment is locked until the customer approves on WhatsApp or in the Estimate tab.")
            st.button("📋 Open Estimate", key=f"blocked_open_{job['id']}", on_click=ui.goto, args=("estimate", job["id"]))


# ----------------------------------------------------------------------------- mechanic dashboard
def _set_status(job_id: str, status: str, msg: str, final_cost: int | None = None) -> None:
    ok, _ = ui.cb_call(api.set_status, job_id, status, final_cost=final_cost)
    if ok:
        ui.flash(msg)


def _set_fault(job_id: str, item_id: str, key: str) -> None:
    ui.cb_call(api.set_fault, job_id, item_id, bool(st.session_state.get(key)))


def _billable_items(job: dict) -> tuple[list[dict], list[dict], int]:
    """Return (billed_items, skipped_unconfirmed_items, final_total)."""
    approved = [i for i in job.get("line_items", []) if i.get("customer_approved")]
    has_confirmed = any(i["item_type"] != "labour" and i.get("fault_status") == "confirmed_fault" for i in approved)
    if not has_confirmed:
        total = job.get("final_cost") if job.get("final_cost") is not None else sum(int(i["unit_price"]) for i in approved)
        return approved, [], int(total)
    billed = [i for i in approved if i["item_type"] == "labour" or i.get("fault_status") == "confirmed_fault"]
    unconfirmed = [i for i in approved if i["item_type"] != "labour" and i.get("fault_status") != "confirmed_fault"]
    return billed, unconfirmed, sum(int(i["unit_price"]) for i in billed)


def _receipt_text(job: dict) -> str:
    billed, unconfirmed, total = _billable_items(job)
    lines = [
        "==========================================",
        "        GARAGEBOL FINAL ESTIMATION RECEIPT",
        "==========================================",
        f"Job Card : {job['job_card_number']}",
        f"Date     : {ui.fmt_ist(job.get('completed_at') or job.get('created_at'))}",
        f"Customer : {job['customer_name']} ({job.get('customer_phone') or 'N/A'})",
        f"Vehicle  : {job['bike_model']} ({job['registration_number']})",
        f"Mechanic : {job.get('assigned_mechanic_name') or 'Assigned Mechanic'}",
        "------------------------------------------",
    ]
    for idx, it in enumerate(billed, 1):
        lines.append(f"{idx}. {it['part_name']:<28} {ui.inr(it['unit_price']):>10}")
    if unconfirmed:
        lines.append("------------------------------------------")
        lines.append("Not performed (no fault confirmed):")
        for it in unconfirmed:
            lines.append(f"   - {it['part_name']:<26} {'₹0':>10}")
    lines += [
        "------------------------------------------",
        f"FINAL TOTAL: {ui.inr(total)}",
        "==========================================",
    ]
    return "\n".join(lines)


def _mechanic_card(job: dict) -> None:
    jid, v = job["id"], job["version"]
    pending = next((r for r in job["revision_history"] if r["status"] == "Pending"), None)
    stage = "Work Completed" if job["status"] == "Ready for Delivery" else (job.get("repair_stage") or "Assigned")
    _billed, _unconfirmed, final_receipt_total = _billable_items(job)
    custom_items = [
        i for i in job["line_items"]
        if i.get("customer_approved") and (i.get("is_custom_customer_issue") or i.get("needs_final_mechanic_pricing"))
    ]
    with st.container(border=True):
        if job["status"] == "Ready for Delivery":
            st.markdown('<span class="gb-green-marker"></span>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="gb-card-title">🏍️ {ui.esc(job["bike_model"])} · {ui.plate(job["registration_number"])}</div>'
            f'<div class="gb-meta">{ui.esc(job["job_card_number"])} · 👤 {ui.esc(job["customer_name"])} · '
            f'👷 {ui.esc(job["assigned_mechanic_name"])}</div>'
            f'<div class="gb-row">{ui.status_badge(job)} {ui.badge(stage, "blue" if stage != "Ready for Delivery" else "green")}</div>',
            unsafe_allow_html=True)
        if pending:
            ui.banner("amber", f"🟠 <b>Revised estimate awaiting customer approval</b> ({ui.inr(pending['revised_total'])}). "
                               f"Do NOT start the extra work: {ui.esc(pending['reason'])}")

        if custom_items and job["status"] in ("On Ramp", "Ready for Delivery"):
            ui.banner("blue", "🔧 Customer added custom issue(s) at <b>₹1,000 base price</b>. Enter the actual final price below for the Final Estimation Receipt:")
            with st.form(f"final_price_form_{jid}_v{v}"):
                new_prices: dict[str, int] = {}
                for it in custom_items:
                    new_prices[it["item_id"]] = int(st.number_input(
                        f"Actual price (₹) for: {it['part_name']}",
                        min_value=0, max_value=1_000_000, step=50,
                        value=int(it["unit_price"]),
                        key=f"fp_{jid}_{it['item_id']}_v{v}",
                    ))
                if st.form_submit_button("💾 Save Actual Final Price(s)", type="primary"):
                    ok_p, _ = ui.call(api.update_final_prices, jid, new_prices)
                    if ok_p:
                        ui.flash("Actual custom-item prices saved to Final Estimation Receipt")
                        st.rerun()

        st.markdown("**Reported issues - tick when you confirm the fault**")
        for it in job["line_items"]:
            if it["item_type"] == "labour" or not it["customer_approved"]:
                continue
            key = f"mfault_{jid}_{it['item_id']}_v{v}"
            label = it["reported_issue"] or it["part_name"]
            st.checkbox(f"{label}  ({it['part_name']})", value=it["fault_status"] == "confirmed_fault", key=key,
                        on_change=_set_fault, args=(jid, it["item_id"], key), disabled=job["status"] == "Delivered")

        st.markdown("**Customer-approved repair items**")
        st.markdown(ui.bill_table(job, show_approval=True), unsafe_allow_html=True)

        if job["status"] == "On Ramp":
            if _unconfirmed:
                st.caption(
                    f"💡 Final receipt total (confirmed faults + labour): **{ui.inr(final_receipt_total)}** "
                    f"(excluding {len(_unconfirmed)} unticked item(s))."
                )
            c1, c2 = st.columns(2)
            c1.button("🔧 Mark In Progress (On Ramp)", key=f"prog_{jid}", disabled=(stage == "In Progress"), on_click=_set_status,
                      args=(jid, "On Ramp", "Marked In Progress"))
            c2.button("✅ Mark Ready for Delivery", key=f"ready_{jid}", type="primary", disabled=bool(pending), on_click=_set_status,
                      args=(jid, "Ready for Delivery", "Ready for Delivery - final receipt recorded", final_receipt_total))
            st.button("➕ Report Extra Problem / Revised Estimate", key=f"extra_{jid}", on_click=ui.goto, args=("estimate", jid))
        elif job["status"] == "Ready for Delivery":
            st.markdown(f'<div class="gb-amount">{ui.inr(final_receipt_total)}<small>final receipt total</small></div>',
                        unsafe_allow_html=True)
            with st.expander("🧾 Final Estimation Receipt"):
                receipt = _receipt_text(job)
                st.code(receipt, language="text")
                st.download_button("⬇️ Download Receipt (.txt)", data=receipt, file_name=f"{job['job_card_number']}_receipt.txt",
                                   mime="text/plain", key=f"dl_{jid}")
            st.button("🏁 Mark Delivered", key=f"deliver_{jid}", type="primary", on_click=_set_status,
                      args=(jid, "Delivered", "Vehicle delivered 🏁"))


def _dashboard(mechanics: list[dict]) -> None:
    ids = ["all"] + [m["id"] for m in mechanics]
    names = {m["id"]: f"{m['name']} ({m['active_jobs']} on ramp)" for m in mechanics}
    names["all"] = "All mechanics"
    if st.session_state.get("mech_filter") not in ids:
        st.session_state["mech_filter"] = "all"
    who = st.selectbox("Show bikes for", ids, key="mech_filter", format_func=lambda i: names[i])
    params = {"mechanic_id": who} if who != "all" else {}
    ok, jobs = ui.call(api.list_jobs, **params)
    if not ok:
        return
    jobs = [j for j in jobs if j["status"] in ("On Ramp", "Ready for Delivery") and j.get("assigned_mechanic_id")]
    jobs.sort(key=lambda j: (j["status"] != "On Ramp", j["created_at"]))
    if not jobs:
        st.info("No bikes assigned yet. Approve an estimate and assign a mechanic first.", icon="🔧")
    for job in jobs:
        _mechanic_card(job)


def render() -> None:
    ok, mechanics = ui.call(api.list_mechanics)
    if not ok:
        return
    view = st.radio("View", list(VIEWS), key="nav_mech_view", horizontal=True, label_visibility="collapsed",
                    format_func=lambda k: VIEWS[k])
    if view == "assign":
        ok, jobs = ui.call(api.list_jobs, status="Waiting Approval")
        if ok:
            _assignment(jobs, mechanics)
    else:
        _dashboard(mechanics)
