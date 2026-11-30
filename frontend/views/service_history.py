"""Cloud vehicle service history (search MongoDB Atlas by registration number or customer name)."""
from __future__ import annotations

import streamlit as st

from frontend import api_client as api
from frontend.components import ui


def _visit(job: dict) -> None:
    done = job["status"] in ("Ready for Delivery", "Delivered")
    final = job.get("final_cost")
    title = f"{ui.fmt_ist(job['created_at'])} · {job['job_card_number']} · {job['status']}"
    with st.expander(title):
        issues = ", ".join(job.get("reported_issues") or []) or "-"
        confirmed = [i["part_name"] for i in job["line_items"] if i["fault_status"] == "confirmed_fault"]
        replaced = [i["part_name"] for i in job["line_items"] if i["item_type"] != "labour" and i["customer_approved"] and done]
        skipped = [i["part_name"] for i in job["line_items"] if not i["customer_approved"] and job["approval_status"] != "Pending"]
        st.markdown(
            f'<div class="gb-meta">🔗 Job Card <b>{ui.esc(job["job_card_number"])}</b>'
            + (f' · Inspection <b>{ui.esc(job["inspection_id"])}</b>' if job.get("inspection_id") else "")
            + f'<br>🗣️ Reported issues: {ui.esc(issues)}'
            f'<br>✔ Confirmed faults: {ui.esc(", ".join(confirmed) or "none recorded")}'
            f'<br>🔩 Parts / services done: {ui.esc(", ".join(replaced) or ("pending" if not done else "none"))}'
            + (f'<br>⏭️ Not approved / skipped: {ui.esc(", ".join(skipped))}' if skipped else "")
            + f'<br>👷 Mechanic: {ui.esc(job.get("assigned_mechanic_name") or "not assigned")}</div>'
            f'<div class="gb-row">{ui.status_badge(job)} {ui.approval_badge(job)}</div>'
            f'<div class="gb-amount" style="font-size:20px">Estimated {ui.inr(job["estimated_total"])} → '
            f'Approved {ui.inr(job["approved_total"])}'
            + (f' → Final {ui.inr(final)}' if final is not None else "") + "</div>", unsafe_allow_html=True)
        st.markdown(ui.bill_table(job, show_approval=ui.is_approved(job) or job["status"] != "Waiting Approval"), unsafe_allow_html=True)
        if job["revision_history"]:
            st.markdown("**Revision log**")
            for r in job["revision_history"]:
                added = ", ".join(f"{i['part_name']} {ui.inr(i['unit_price'])}" for i in r["added_items"])
                st.markdown(f"- #{r['revision_no']} **{r['status']}** - {r['reason']} ({added}): "
                            f"{ui.inr(r['previous_total'])} → {ui.inr(r['revised_total'])}")


def render() -> None:
    st.markdown("### 📚 Cloud Vehicle Service History")
    st.caption("Search MongoDB Atlas by registration number (any spacing) or customer name.")
    q = st.text_input("Search", key="history_q", placeholder="AP05 CX 4412  or  Ramesh", label_visibility="collapsed")
    ok, data = ui.call(api.search_history, q.strip())
    if not ok:
        return
    if not data["vehicles"]:
        st.info("No history found. Try another registration number or customer name.", icon="🔎")
        return
    st.caption(f"{data['count']} vehicle(s) found" + ("" if q.strip() else " - showing the most recent"))
    for n, veh in enumerate(data["vehicles"]):
        with st.container(border=True):
            st.markdown(
                f'<div class="gb-card-title">🏍️ {ui.esc(veh["bike_model"])}</div>'
                f'<div class="gb-row">{ui.plate(veh["registration_number"])} <span class="gb-meta" style="margin:0">👤 {ui.esc(veh["customer_name"])}</span></div>'
                f'<div class="gb-meta">{veh["total_visits"]} service visit(s) · {len(veh["inspections"])} inspection report(s) · '
                f'last seen {ui.esc(ui.fmt_ist(veh["last_visit"]))}</div>', unsafe_allow_html=True)
            for job in veh["visits"]:
                _visit(job)
            for insp in veh["inspections"]:
                with st.expander(f"🔍 Inspection {insp['inspection_code']} · {ui.fmt_ist(insp['created_at'])}"):
                    for f in insp["structured_findings"]:
                        st.markdown(f"- **{f['component']}** - {f['reported_problem']} ({f['severity']}, {f['classification']}): {f['suggested_action']}")
