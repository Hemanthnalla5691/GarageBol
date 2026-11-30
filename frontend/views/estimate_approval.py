"""Estimate editor, quick-price chips, audio readback, automated WhatsApp Business workflow,
customer customize form, approval and mid-repair revised-estimate flow."""
from __future__ import annotations

from typing import Callable

import streamlit as st

from frontend import api_client as api
from frontend.api_client import ApiError
from frontend.components import ui
from frontend.components.tts_component import render_read_aloud

QUICK_PRICES = (150, 300, 500)
ITEM_FIELDS = ("item_id", "reported_issue", "part_name", "item_type", "fault_status", "needs_inspection",
               "unit_price", "is_optional", "is_custom_customer_issue", "needs_final_mechanic_pricing", "part_code")


def _payload_items(job: dict) -> list[dict]:
    return [{k: it.get(k) for k in ITEM_FIELDS} for it in job["line_items"]]


# ----------------------------------------------------------------------------- save helpers (widget callbacks)
def _save(job_id: str, mutate: Callable[[list[dict]], None], message: str | None = None, **extra) -> None:
    """Re-fetch the job, apply ``mutate`` to its line items and PUT the whole estimate to MongoDB."""
    try:
        job = api.get_job(job_id)
        items = _payload_items(job)
        mutate(items)
        api.update_estimate(job_id, {"line_items": items, **extra})
        if message:
            ui.flash(message)
    except ApiError as exc:
        ui.flash(str(exc), "error")


def _find(items: list[dict], item_id: str) -> dict:
    return next(i for i in items if i["item_id"] == item_id)


def cb_price(job_id: str, item_id: str, key: str) -> None:
    value = int(st.session_state.get(key) or 0)
    _save(job_id, lambda items: _find(items, item_id).update(unit_price=value), f"Price saved: {ui.inr(value)}")


def cb_chip(job_id: str, item_id: str, price: int) -> None:
    _save(job_id, lambda items: _find(items, item_id).update(unit_price=price), f"Quick price {ui.inr(price)} saved")


def cb_fault(job_id: str, item_id: str, key: str) -> None:
    confirmed = bool(st.session_state.get(key))

    def mutate(items: list[dict]) -> None:
        it = _find(items, item_id)
        it["fault_status"] = "confirmed_fault" if confirmed else ("needs_inspection" if it["needs_inspection"] else "reported_only")

    _save(job_id, mutate, "Marked as confirmed mechanical fault" if confirmed else "Back to reported problem")


def cb_optional(job_id: str, item_id: str, key: str) -> None:
    flag = bool(st.session_state.get(key))
    _save(job_id, lambda items: _find(items, item_id).update(is_optional=flag),
          "Marked optional - customer can skip it" if flag else "Marked as required")


def cb_remove(job_id: str, item_id: str) -> None:
    _save(job_id, lambda items: items.remove(_find(items, item_id)), "Item removed")


def cb_reopen(job_id: str) -> None:
    _save(job_id, lambda items: None, "Estimate re-opened for editing - approval reset to Pending")


# ----------------------------------------------------------------------------- editor
def _item_editor(job: dict, item: dict, amber: bool) -> None:
    jid, iid, v = job["id"], item["item_id"], job["version"]
    confirmed = item["fault_status"] == "confirmed_fault"
    with st.container(border=True):
        if amber:
            st.markdown('<span class="gb-amber-marker"></span>', unsafe_allow_html=True)
        status = ui.badge("Confirmed Mechanical Fault", "green") if confirmed else (
            ui.badge("⚠️ Needs Inspection / Quick Price", "amber") if item["needs_inspection"] else ui.badge("Reported Problem", "grey"))
        extra_tag = ""
        if item.get("needs_final_mechanic_pricing"):
            extra_tag = " " + ui.badge("Custom Issue · Base ₹1,000 (Mechanic confirms final price)", "blue")
        issue = f'<div class="gb-meta">Reported: “{ui.esc(item["reported_issue"])}”</div>' if item.get("reported_issue") else ""
        st.markdown(f'<div class="gb-card-title">{ui.esc(item["part_name"])}</div>{issue}<div class="gb-row">{status}{extra_tag}</div>',
                    unsafe_allow_html=True)

        if amber:
            tail = "" if item["unit_price"] else " - price not set yet"
            st.markdown(f'<div class="gb-meta" style="color:#78350F"><b>Tap a quick price</b> or type your own{tail}:</div>',
                        unsafe_allow_html=True)
            with st.container(key=f"chips_{jid}_{iid}"):
                cols = st.columns(len(QUICK_PRICES))
                for col, p in zip(cols, QUICK_PRICES):
                    col.button(ui.inr(p), key=f"chip_{p}_{jid}_{iid}", on_click=cb_chip, args=(jid, iid, p))

        pk = f"price_{jid}_{iid}_v{v}"
        st.number_input("Price (₹)", min_value=0, max_value=1_000_000, step=10, value=int(item["unit_price"]), key=pk,
                        on_change=cb_price, args=(jid, iid, pk))
        c1, c2 = st.columns(2)
        fk, ok_ = f"fault_{jid}_{iid}_v{v}", f"opt_{jid}_{iid}_v{v}"
        c1.checkbox("Confirmed Mechanical Fault", value=confirmed, key=fk, on_change=cb_fault, args=(jid, iid, fk))
        c2.checkbox("Optional repair (customer may skip)", value=bool(item["is_optional"]), key=ok_,
                    on_change=cb_optional, args=(jid, iid, ok_))
        st.button("🗑️ Remove item", key=f"del_{jid}_{iid}", on_click=cb_remove, args=(jid, iid))


def _totals_card(job: dict) -> None:
    items = job["line_items"]
    optional = sum(i["unit_price"] for i in items if i.get("is_optional"))
    st.markdown(
        '<div class="gb-card-title">Total Estimated Amount</div>'
        f'<div class="gb-amount" style="font-size:34px">{ui.inr(job["estimated_total"])}</div>'
        f'<div class="gb-meta">Spare parts {ui.inr(job["parts_total"])} · Labour {ui.inr(job["labour_charges"])} · '
        f'Additional {ui.inr(job["additional_charges"])} · of which optional {ui.inr(optional)}</div>',
        unsafe_allow_html=True)


def _editor(job: dict) -> None:
    jid, v = job["id"], job["version"]
    items = job["line_items"]
    amber = [i for i in items if i["needs_inspection"] and i["fault_status"] != "confirmed_fault"]
    parts = [i for i in items if i not in amber and i["item_type"] == "part"]
    labour = [i for i in items if i not in amber and i["item_type"] == "labour"]
    extra = [i for i in items if i not in amber and i["item_type"] == "additional"]

    if amber:
        st.markdown("#### ⚠️ Needs Inspection / Quick Price")
        ui.banner("amber", "These problems are unclear. Check the bike, then tap a quick price or type the real price. "
                           "Tick <b>Confirmed Mechanical Fault</b> only after you have verified it.")
        for it in amber:
            _item_editor(job, it, True)
    if parts:
        st.markdown("#### 🔩 Reported Issues & Suggested Spare Parts")
        for it in parts:
            _item_editor(job, it, False)
    if labour:
        st.markdown("#### 🛠️ Labour Charges")
        for it in labour:
            _item_editor(job, it, False)
    if extra:
        st.markdown("#### ➕ Additional Charges")
        for it in extra:
            _item_editor(job, it, False)

    with st.expander("➕ Add custom part / additional charge"):
        with st.form(f"add_item_{jid}_v{v}", clear_on_submit=True):
            name = st.text_input("Part or charge name", key=f"add_name_{jid}_v{v}")
            c1, c2 = st.columns(2)
            price = c1.number_input("Price (₹)", min_value=0, max_value=1_000_000, step=10, value=0, key=f"add_price_{jid}_v{v}")
            kind = c2.selectbox("Type", ["Spare part", "Additional charge", "Labour"], key=f"add_type_{jid}_v{v}")
            optional = st.checkbox("Optional repair", key=f"add_opt_{jid}_v{v}")
            if st.form_submit_button("➕ Add Item", type="primary"):
                if not name.strip():
                    st.warning("Please enter a name.")
                else:
                    t = {"Spare part": "part", "Additional charge": "additional", "Labour": "labour"}[kind]
                    new = {"item_id": None, "reported_issue": "Added by advisor", "part_name": name.strip(), "item_type": t,
                           "fault_status": "confirmed_fault", "needs_inspection": False, "unit_price": int(price),
                           "is_optional": optional, "part_code": None}
                    _save(jid, lambda its: its.append(new), f"Added {name.strip()}")
                    st.rerun()

    with st.container(border=True):
        _totals_card(job)
        with st.form(f"details_{jid}_v{v}"):
            st.markdown("**Vehicle & customer details** (phone is needed for WhatsApp Business delivery)")
            c1, c2 = st.columns(2)
            name = c1.text_input("Customer name", value=job["customer_name"], key=f"d_name_{jid}_v{v}")
            phone = c2.text_input("Customer phone (10 digits)", value=job.get("customer_phone", ""), key=f"d_phone_{jid}_v{v}")
            model = c1.text_input("Bike model", value=job["bike_model"], key=f"d_model_{jid}_v{v}")
            reg = c2.text_input("Registration number", value=job["registration_number"], key=f"d_reg_{jid}_v{v}")
            notes = st.text_area("Advisor notes", value=job.get("customer_notes", ""), key=f"d_notes_{jid}_v{v}", height=80)
            if st.form_submit_button("💾 Save Estimate", type="primary"):
                _save(jid, lambda its: None, "Estimate saved to MongoDB", customer_name=name, customer_phone=phone,
                      bike_model=model, registration_number=reg, customer_notes=notes)
                st.rerun()


# ----------------------------------------------------------------------------- customer customize form (DISCUSS)
def render_customer_customize_form(job: dict, standalone: bool = False) -> None:
    """Interactive Customize / Discuss form: toggle items, add catalogue parts or custom ₹1,000 issues."""
    jid, v = job["id"], job["version"]
    if job["status"] != "Waiting Approval":
        ui.banner("blue", f"This Job Card is already <b>{ui.esc(job['status'])}</b> ({ui.esc(job['approval_status'])}).")
        return

    ok_parts, catalogue = ui.call(api.list_parts)
    if not ok_parts:
        catalogue = []

    with st.container(border=True):
        st.markdown("#### 📝 Customize Issues & Estimate Form")
        st.caption("Select items to include, pick extra catalogue repairs, or describe any unlisted issue "
                   "(added at a **₹1,000 base price**; the mechanic updates the exact price on the final receipt).")

        existing_codes = {it.get("part_code") for it in job["line_items"] if it.get("part_code")}
        keep_ids: list[str] = []

        st.markdown("**Current items on Job Card**")
        for it in job["line_items"]:
            price_lbl = "TBC" if (it["unit_price"] == 0 and it.get("needs_inspection")) else ui.inr(it["unit_price"])
            if it.get("is_optional"):
                checked = st.checkbox(
                    f"{it['part_name']} — {price_lbl} (Optional)",
                    value=True,
                    key=f"custform_opt_{jid}_{it['item_id']}_v{v}_{standalone}",
                )
                if checked:
                    keep_ids.append(it["item_id"])
            else:
                st.markdown(f"- ✅ **{it['part_name']}** — {price_lbl}")
                keep_ids.append(it["item_id"])

        available = [p for p in catalogue if p.get("category") != "labour" and p["part_code"] not in existing_codes]
        code_map = {f"{p['name']} ({ui.inr(p['price'])})": p["part_code"] for p in available}
        selected_labels = st.multiselect(
            "Add known issues / parts from service menu",
            list(code_map.keys()),
            key=f"custform_cat_{jid}_v{v}_{standalone}",
        )
        added_codes = [code_map[lbl] for lbl in selected_labels]

        custom_raw = st.text_area(
            "Other issue not in the list? (one per line — ₹1,000 base price each)",
            key=f"custform_custom_{jid}_v{v}_{standalone}",
            placeholder="e.g. Rear suspension squeaking sound\nHandlebar alignment bent",
            height=80,
        )
        custom_issues = [line.strip() for line in custom_raw.splitlines() if line.strip()]
        remark = st.text_input("Customer note / remark (optional)", key=f"custform_rem_{jid}_v{v}_{standalone}")

        c1, c2 = st.columns(2)
        if c1.button("📤 Update Job Card & Send Updated Estimate", key=f"custform_send_{jid}_{standalone}", type="primary"):
            ok, res = ui.call(
                api.customer_customize,
                jid,
                keep_ids,
                added_codes,
                custom_issues,
                remark=remark,
                auto_approve=False,
            )
            if ok:
                new_total = res["job"]["estimated_total"]
                ui.flash(f"Job Card updated · New estimate {ui.inr(new_total)} sent via WhatsApp! Reply APPROVE to start work.")
                st.rerun()
        if c2.button("✅ Update & Approve Immediately", key=f"custform_approve_{jid}_{standalone}"):
            ok, res = ui.call(
                api.customer_customize,
                jid,
                keep_ids,
                added_codes,
                custom_issues,
                remark=remark,
                auto_approve=True,
            )
            if ok:
                ui.flash(f"Updated & approved ({ui.inr(res['job']['approved_total'])}) · Sent to Mechanic Assignment!")
                st.rerun()


# ----------------------------------------------------------------------------- whatsapp business automation
def _whatsapp(job: dict, kind: str | None = None, label: str = "💬 Open in WhatsApp (wa.me)") -> None:
    jid = job["id"]
    ok, wa = ui.call(api.whatsapp_preview, jid, kind)
    if not ok:
        return
    mode_label = "Meta WhatsApp Cloud API" if wa.get("business_api_configured") else "Automated Business Bot"
    wa_status = wa.get("whatsapp_status") or "Not Sent"
    st.markdown(
        f'<div class="gb-row">{ui.badge(mode_label, "blue")} {ui.badge(f"Status: {wa_status}", "green" if "Approved" in wa_status else "amber")}</div>',
        unsafe_allow_html=True,
    )
    if not wa["phone_valid"]:
        ui.banner("amber", "No valid 10-digit customer phone yet. Add it under <b>Vehicle & customer details</b> "
                           "to send to a real WhatsApp number (the automated Business Bot still works for demo/testing).")
    st.markdown(ui.whatsapp_bubble(wa["message"], job["customer_name"]), unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    if c1.button("🤖 Send Automated WhatsApp Business Message", key=f"wa_auto_send_{jid}_{wa['kind']}", type="primary"):
        ok_s, res = ui.call(api.whatsapp_send, jid, kind)
        if ok_s:
            mode = res["delivery"]["mode"]
            ui.flash(f"Estimate sent automatically via {mode} · Waiting for customer APPROVE / DISCUSS reply")
            st.rerun()
    c2.markdown(ui.link_button(label, wa["wa_url"], "green"), unsafe_allow_html=True)

    portal_url = wa.get("portal_url", "")
    if portal_url:
        st.caption(f"Shareable Customer Customize / Approval Link: `{portal_url}`")

    msgs = wa.get("whatsapp_messages") or []
    if msgs:
        st.markdown("#### 💬 Automated WhatsApp Business Conversation")
        st.markdown(ui.whatsapp_thread(msgs, job["customer_name"]), unsafe_allow_html=True)

    if job["status"] == "Waiting Approval" or _pending_revision(job):
        with st.container(border=True):
            st.markdown("**Customer Automated Reply (WhatsApp Bot Webhook / Simulator)**")
            r1, r2, r3 = st.columns(3)
            if r1.button("✅ Customer Replies: APPROVE", key=f"wa_sim_app_{jid}_{wa['kind']}"):
                ok_r, res = ui.call(api.whatsapp_reply, jid, "APPROVE")
                if ok_r:
                    ui.flash("Customer replied APPROVE -> Auto-confirmed & unlocked Mechanic Assignment!")
                    st.rerun()
            if r2.button("📝 Customer Replies: DISCUSS", key=f"wa_sim_dis_{jid}_{wa['kind']}"):
                ok_r, res = ui.call(api.whatsapp_reply, jid, "DISCUSS")
                if ok_r:
                    st.session_state[f"show_discuss_{jid}"] = True
                    ui.flash("Customer replied DISCUSS -> Automated Customize Form link sent!", "warning")
                    st.rerun()
            if r3.button("❌ Customer Replies: NO", key=f"wa_sim_no_{jid}_{wa['kind']}"):
                ok_r, res = ui.call(api.whatsapp_reply, jid, "NO")
                if ok_r:
                    ui.flash("Customer replied NO -> Automated pause message sent.", "warning")
                    st.rerun()

            custom_reply = st.text_input("Or send custom WhatsApp reply text", key=f"wa_custom_reply_{jid}_{job['version']}",
                                         placeholder="APPROVE / DISCUSS / YES / NO")
            if st.button("📨 Send Customer Reply", key=f"wa_custom_reply_btn_{jid}"):
                if custom_reply.strip():
                    ok_r, _ = ui.call(api.whatsapp_reply, jid, custom_reply.strip())
                    if ok_r:
                        if "DISCUSS" in custom_reply.upper():
                            st.session_state[f"show_discuss_{jid}"] = True
                        ui.flash("WhatsApp reply processed by Business Bot")
                        st.rerun()

    show_form = (
        job["status"] == "Waiting Approval"
        and (
            st.session_state.get(f"show_discuss_{jid}")
            or wa_status == "Discuss Form Sent"
            or job.get("approval_status") == "Rejected"
        )
    )
    if job["status"] == "Waiting Approval":
        with st.expander("📝 Customer Customize / Discuss Issues Form (Base ₹1,000 for custom issues)", expanded=bool(show_form)):
            render_customer_customize_form(job)


# ----------------------------------------------------------------------------- customer approval
def _customer_panel(job: dict) -> None:
    jid, v = job["id"], job["version"]
    items = job["line_items"]
    optional = [i for i in items if i["is_optional"]]
    required = [i for i in items if not i["is_optional"]]
    st.markdown("**Required work**")
    for it in required:
        price = "price TBC" if (it["unit_price"] == 0 and it["needs_inspection"]) else ui.inr(it["unit_price"])
        suffix = " (base ₹1,000 - mechanic confirms final)" if it.get("needs_final_mechanic_pricing") else ""
        st.markdown(f"- {it['part_name']} — **{price}**{suffix}")
    selection: dict[str, bool] = {}
    if optional:
        st.markdown("**Optional repairs — customer can switch each one on or off**")
        for it in optional:
            selection[it["item_id"]] = st.checkbox(f"{it['part_name']} — {ui.inr(it['unit_price'])}", value=True,
                                                   key=f"cust_opt_{jid}_{it['item_id']}_v{v}")
    approved_total = sum(i["unit_price"] for i in required) + sum(
        i["unit_price"] for i in optional if selection.get(i["item_id"], True))
    st.markdown(f'<div class="gb-card-title">Approved Total (live)</div><div class="gb-amount">{ui.inr(approved_total)}</div>',
                unsafe_allow_html=True)
    remark = st.text_input("Customer remark (optional)", key=f"remark_{jid}_v{v}")
    c1, c2 = st.columns(2)
    if c1.button("✅ Approve Work", key=f"approve_work_{jid}"):
        ok, _ = ui.call(api.customer_action, jid, "approve", selection, remark)
        if ok:
            ui.flash(f"Work approved · Approved total {ui.inr(approved_total)} · Mechanic assignment unlocked")
            st.rerun()
    if c2.button("❌ Reject / Discuss Estimate", key=f"reject_work_{jid}"):
        ok, _ = ui.call(api.customer_action, jid, "reject", {}, remark)
        if ok:
            ui.flash("Estimate rejected - customize form opened or advisor can edit", "warning")
            st.rerun()


# ----------------------------------------------------------------------------- revisions
def _pending_revision(job: dict):
    return next((r for r in reversed(job["revision_history"]) if r["status"] == "Pending"), None)


def _revision_section(job: dict) -> None:
    jid, v = job["id"], job["version"]
    pending = _pending_revision(job)
    if pending:
        st.markdown("### 🟠 Revised Estimate - Awaiting Customer")
        ui.banner("amber", f"Revision #{pending['revision_no']}: <b>{ui.esc(pending['reason'])}</b><br>"
                           f"Previous approved {ui.inr(pending['previous_total'])} + new items "
                           f"{ui.inr(pending['revised_total'] - pending['previous_total'])} = "
                           f"<b>Revised total {ui.inr(pending['revised_total'])}</b>. Do not start the extra work yet.")
        _whatsapp(job, "revised", "📲 Send Revised Estimate")
        c1, c2 = st.columns(2)
        if c1.button("✅ Approve Revised Estimate", key=f"approve_rev_{jid}"):
            ok, _ = ui.call(api.revision_action, jid, "approve")
            if ok:
                ui.flash(f"Revised estimate approved · Bill is now {ui.inr(pending['revised_total'])}")
                st.rerun()
        if c2.button("❌ Decline Extra Work", key=f"reject_rev_{jid}"):
            ok, _ = ui.call(api.revision_action, jid, "decline")
            if ok:
                ui.flash("Extra work declined - bill unchanged", "warning")
                st.rerun()
    elif job["status"] == "On Ramp":
        with st.expander("➕ Report Extra Problem & Send Revised Estimate", expanded=False):
            st.caption("Found something else while the bike is on the ramp? Add it here - the customer must approve it on WhatsApp first.")
            with st.form(f"revision_{jid}_v{v}", clear_on_submit=True):
                reason = st.text_input("What did you find?", key=f"rev_reason_{jid}_v{v}", placeholder="e.g. Chain very loose")
                rows = []
                for n in range(3):
                    c1, c2 = st.columns([3, 1])
                    nm = c1.text_input(f"Extra item {n + 1}", key=f"rev_name_{n}_{jid}_v{v}")
                    pr = c2.number_input("₹", min_value=0, max_value=1_000_000, step=10, value=0, key=f"rev_price_{n}_{jid}_v{v}")
                    rows.append((nm, pr))
                if st.form_submit_button("📲 Create Revised Estimate", type="primary"):
                    items = [{"part_name": n.strip(), "unit_price": int(p), "item_type": "part", "reported_issue": reason.strip()}
                             for n, p in rows if n.strip()]
                    if len(reason.strip()) < 3 or not items:
                        st.warning("Please describe the problem and add at least one extra item.")
                    else:
                        ok, _ = ui.call(api.create_revision, jid, reason.strip(), items)
                        if ok:
                            ui.flash("Revised estimate created - waiting for customer approval", "warning")
                            st.rerun()
    if job["revision_history"]:
        with st.expander(f"📜 Revision log ({len(job['revision_history'])})"):
            for r in job["revision_history"]:
                kind = {"Approved": "green", "Declined": "red", "Pending": "amber"}.get(r["status"], "grey")
                added = ", ".join(f"{i['part_name']} {ui.inr(i['unit_price'])}" for i in r["added_items"])
                st.markdown(f'<div class="gb-meta"><b>#{r["revision_no"]}</b> {ui.badge(r["status"], kind)} {ui.esc(r["reason"])} · '
                            f'{ui.esc(added)} · {ui.inr(r["previous_total"])} → {ui.inr(r["revised_total"])} · '
                            f'{ui.esc(ui.fmt_ist(r["created_at"]))}</div>', unsafe_allow_html=True)


# ----------------------------------------------------------------------------- page
def render() -> None:
    ok, jobs = ui.call(api.list_jobs)
    if not ok:
        return
    if not jobs:
        st.info("No job cards yet. Create one from the Dashboard (voice or sample input).", icon="🛵")
        st.button("🏠 Go to Dashboard", key="est_to_dash", type="primary", on_click=ui.goto, args=("dashboard",))
        return
    ids = [j["id"] for j in jobs]
    labels = {j["id"]: ui.job_label(j) for j in jobs}
    wanted = st.session_state.get("selected_job_id")
    if wanted and wanted not in ids:
        ok, extra = ui.call(api.get_job, wanted)
        if ok:
            ids.insert(0, wanted)
            labels[wanted] = ui.job_label(extra)
    if st.session_state.get("estimate_job_select") not in ids:
        st.session_state["estimate_job_select"] = wanted if wanted in ids else ids[0]
    chosen = st.selectbox("Job card", ids, key="estimate_job_select", format_func=lambda i: labels.get(i, i))
    st.session_state["selected_job_id"] = chosen

    ok, job = ui.call(api.get_job, chosen)
    if not ok:
        return
    jid = job["id"]
    approved = ui.is_approved(job)
    editable = job["status"] == "Waiting Approval" and job["approval_status"] in ("Pending", "Rejected")

    with st.container(border=True):
        src = {"voice_dashboard": "🎙️ Voice", "sample_input": "⚡ Sample", "showroom_inspection": "🔍 Showroom inspection"}.get(job["source"], job["source"])
        st.markdown(
            f'<div class="gb-card-title">{ui.esc(job["job_card_number"])} · 🏍️ {ui.esc(job["bike_model"])}</div>'
            f'<div class="gb-row">{ui.plate(job["registration_number"])} <span class="gb-meta" style="margin:0">👤 {ui.esc(job["customer_name"])}'
            f'{" · 📞 " + ui.esc(job["customer_phone"]) if job.get("customer_phone") else ""}</span></div>'
            f'<div class="gb-row">{ui.status_badge(job)} {ui.approval_badge(job)} {ui.badge(src, "grey")}</div>'
            f'<div class="gb-meta">🕒 {ui.esc(ui.fmt_ist(job["created_at"]))}'
            f'{" · 👷 " + ui.esc(job["assigned_mechanic_name"]) if job.get("assigned_mechanic_name") else ""}</div>'
            + (f'<div class="gb-meta">🗣️ “{ui.esc(job["raw_transcript"])}”</div>' if job.get("raw_transcript") else ""),
            unsafe_allow_html=True)

    # ---- 1. editor / read-only bill
    st.markdown("### 1️⃣ Service Advisor Verification")
    if editable:
        if job["approval_status"] == "Rejected":
            ui.banner("red", f"❌ Customer rejected / wants to discuss: <b>{ui.esc(job.get('customer_remark') or '-')}</b>. "
                             "Adjust the estimate below or use the Customer Customize Form, then resend.")
        _editor(job)
    else:
        if job["status"] == "Waiting Approval":
            ui.banner("green", "✅ Customer approved - the estimate is locked. Re-open it only if prices must change.")
            st.button("✏️ Re-open Estimate for Editing", key=f"reopen_{jid}", on_click=cb_reopen, args=(jid,))
        with st.container(border=True):
            st.markdown(ui.bill_table(job, show_approval=approved or job["status"] != "Waiting Approval"), unsafe_allow_html=True)

    # ---- 2. audio
    st.markdown("### 2️⃣ Audio Readback")
    render_read_aloud(job)

    # ---- 3. whatsapp business automation
    st.markdown("### 3️⃣ Automated WhatsApp Business")
    if job["status"] != "On Ramp" or not _pending_revision(job):
        _whatsapp(job, "standard")

    # ---- 4. customer approval
    if job["status"] == "Waiting Approval":
        st.markdown("### 4️⃣ Customer Approval")
        if editable:
            if any(i["needs_inspection"] and i["fault_status"] != "confirmed_fault" and i["unit_price"] == 0 for i in job["line_items"]):
                ui.banner("amber", "Some amber items still have no price (they count as ₹0). Set a quick price before sending if you can.")
            with st.container(border=True):
                _customer_panel(job)
        else:
            ui.banner("green", f"✅ <b>{ui.esc(job['approval_status'])}</b> · Approved total <b>{ui.inr(job['approved_total'])}</b>. "
                               "Mechanic assignment is now unlocked.")
            st.button("👷 Go to Mechanic Assignment", key=f"to_assign_{jid}", type="primary", on_click=ui.goto,
                      args=("mechanic", jid), kwargs={"nav_mech_view": "assign"})
    else:
        ui.banner("blue", f"Work is <b>{ui.esc(job['status'])}</b> · Approved total <b>{ui.inr(job['approved_total'])}</b>"
                          + (f" · Final cost <b>{ui.inr(job['final_cost'])}</b>" if job.get("final_cost") is not None else ""))

    # ---- 5. revisions
    if job["status"] == "On Ramp" or job["revision_history"]:
        st.markdown("### 5️⃣ Mid-Repair Revised Estimate")
        _revision_section(job)
