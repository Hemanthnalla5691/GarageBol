"""End-to-end verification of the GarageBol workflow against a LIVE FastAPI + MongoDB Atlas.

Usage (backend must be running, e.g. via ``python run_garagebol.py``):

    python tests/verify_workflow.py            # uses API_BASE_URL from .env (default http://127.0.0.1:8000)
    python tests/verify_workflow.py http://127.0.0.1:8000

Exit code 0 = every check passed.  Every run creates new demo job cards in Atlas.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:  # optional: pick up API_BASE_URL from .env
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:  # pragma: no cover
    pass

API = (sys.argv[1] if len(sys.argv) > 1 else os.getenv("API_BASE_URL", "http://127.0.0.1:8000")).rstrip("/")
S = requests.Session()
TIMEOUT = 60
PASSED = 0
FAILED: list[str] = []

SAMPLES = [
    ("Activa 5G, AP05 CX 4412, Ramesh, engine oil change, rear brake shoe worn, clutch cable jam, general wash.",
     {"bike": "Activa 5G", "reg": "AP05 CX 4412", "name": "Ramesh", "total": 1230,
      "parts": {"Engine Oil", "Rear Brake Shoe", "Clutch Cable", "General Wash", "Standard Service Labour"}}),
    ("Splendor Plus, TS09 EQ 8821, Kiran, chain sprocket replacement, front tyre puncture, indicator bulb broken.",
     {"bike": "Splendor Plus", "reg": "TS09 EQ 8821", "name": "Kiran", "total": 1390,
      "parts": {"Chain Sprocket Set", "Front Tyre Puncture Repair", "Indicator Bulb", "Standard Service Labour"}}),
    ("Pulsar 150, KA01 MN 3022, Imran, engine oil change, disc pad worn, horn not working, full service.",
     {"bike": "Pulsar 150", "reg": "KA01 MN 3022", "name": "Imran", "total": 1480,
      "parts": {"Engine Oil", "Disc Brake Pad", "Horn Replacement", "Full Service Package Labour"}}),
]
INSPECTION_SAMPLE = "AP05 AB 1234, front brake loose, engine making unusual noise, clutch is tight."


def check(condition: bool, message: str) -> None:
    global PASSED
    if condition:
        PASSED += 1
        print(f"  ✅ {message}")
    else:
        FAILED.append(message)
        print(f"  ❌ {message}")


def call(method: str, path: str, **kwargs) -> requests.Response:
    return S.request(method, f"{API}{path}", timeout=TIMEOUT, **kwargs)


def step(title: str) -> None:
    print(f"\n▶ {title}")


def main() -> int:
    print(f"GarageBol workflow verification  ->  {API}")

    # 1 ------------------------------------------------------------------ health
    step("1. /health (FastAPI + MongoDB Atlas ping)")
    try:
        r = call("GET", "/health")
    except requests.RequestException as exc:
        print(f"  ❌ Cannot reach the API at {API}: {exc}\n     Start it first:  python run_garagebol.py")
        return 1
    check(r.status_code == 200, "GET /health returns 200")
    health = r.json()
    check(health.get("database", {}).get("connected") is True,
          f"MongoDB Atlas ping OK ({health.get('database', {}).get('latency_ms')} ms)"
          if health.get("database", {}).get("connected") else
          f"MongoDB Atlas NOT connected: {health.get('database', {}).get('error')}")
    if not health.get("database", {}).get("connected"):
        return 1

    # reference data
    step("2. Seeded reference data")
    parts = call("GET", "/api/parts").json()
    mechanics = call("GET", "/api/mechanics").json()
    check(len(parts) >= 14, f"spare_parts seeded ({len(parts)} parts)")
    check({m["name"] for m in mechanics} >= {"Suresh Kumar", "Raju Yadav", "Irfan Sheikh", "Karthik Reddy"},
          "4 mechanics seeded")

    # 3 ------------------------------------------------------------------ dashboard samples
    step("3. Dashboard sample voice inputs -> NLP + pricing -> job cards in Atlas")
    jobs: list[dict] = []
    for idx, (text, exp) in enumerate(SAMPLES, 1):
        payload = {"transcript": text, "source": "sample_input"}
        if idx == 1:
            payload["customer_phone"] = "98765 43210"
        r = call("POST", "/api/voice/parse", json=payload)
        check(r.status_code == 201, f"Sample {idx}: POST /api/voice/parse -> 201")
        job = r.json()
        jobs.append(job)
        check(job["bike_model"] == exp["bike"], f"Sample {idx}: bike model = {job['bike_model']}")
        check(job["registration_number"] == exp["reg"], f"Sample {idx}: registration = {job['registration_number']}")
        check(job["customer_name"] == exp["name"], f"Sample {idx}: customer = {job['customer_name']}")
        names = {i["part_name"] for i in job["line_items"]}
        check(names == exp["parts"], f"Sample {idx}: matched items = {sorted(names)}")
        check(job["estimated_total"] == exp["total"], f"Sample {idx}: estimated total = ₹{job['estimated_total']:,}")
        check(job["status"] == "Waiting Approval" and job["approval_status"] == "Pending",
              f"Sample {idx}: status Waiting Approval / Pending")
        check(all(i["fault_status"] != "confirmed_fault" for i in job["line_items"]),
              f"Sample {idx}: nothing pre-marked as confirmed fault")
        check(job["job_card_number"].startswith("GB-") and job["created_at"].endswith("+05:30"),
              f"Sample {idx}: job card {job['job_card_number']} with IST timestamp")

    # 4 ------------------------------------------------------------------ showroom inspection
    step("4. Showroom inspection sample -> inspection report + linked job card")
    r = call("POST", "/api/inspections", json={"transcript": INSPECTION_SAMPLE, "inspector_name": "Verify Script"})
    check(r.status_code == 201, "POST /api/inspections -> 201")
    insp = r.json()
    check(insp["inspection_code"].startswith("INSP-"), f"Inspection code {insp['inspection_code']}")
    check(insp["registration_number"] == "AP05 AB 1234", "Inspection registration parsed")
    check(len(insp["structured_findings"]) == 3, f"{len(insp['structured_findings'])} structured findings")
    ijob = insp["job_card"]
    check(ijob["source"] == "showroom_inspection" and ijob["inspection_id"] == insp["id"],
          "Linked job card created from the inspection")
    amber = [i for i in ijob["line_items"] if i["needs_inspection"]]
    check(len(amber) == 3 and all(i["unit_price"] == 0 and i["fault_status"] == "needs_inspection" for i in amber),
          "3 amber 'Needs Inspection / Quick Price' items at ₹0")
    check(any(x["id"] == insp["id"] for x in call("GET", "/api/inspections").json()), "GET /api/inspections lists it")

    # 5 ------------------------------------------------------------------ quick price + fault confirm
    step("5. Advisor verification: amber quick price ₹300 + confirmed fault")
    items = ijob["line_items"]
    first_amber = next(i for i in items if i["needs_inspection"])
    first_amber["unit_price"] = 300
    r = call("PUT", f"/api/job-cards/{ijob['id']}/estimate", json={"line_items": items})
    check(r.status_code == 200, "PUT /estimate with quick price -> 200")
    updated = r.json()
    check(updated["estimated_total"] == 600, f"Estimated total recalculated to ₹{updated['estimated_total']:,} (300 labour + 300 quick price)")
    r = call("PATCH", f"/api/job-cards/{ijob['id']}/fault", json={"item_id": first_amber["item_id"], "confirmed": True})
    fixed = next(i for i in r.json()["line_items"] if i["item_id"] == first_amber["item_id"])
    check(r.status_code == 200 and fixed["fault_status"] == "confirmed_fault", "Reported problem -> Confirmed Mechanical Fault")

    # 6 ------------------------------------------------------------------ whatsapp preview
    step("6. WhatsApp itemised estimate preview + wa.me link")
    job1 = jobs[0]
    r = call("GET", f"/api/job-cards/{job1['id']}/whatsapp-preview")
    check(r.status_code == 200, "GET /whatsapp-preview -> 200")
    wa = r.json()
    check(wa["kind"] == "standard" and "₹1,230" in wa["message"], "Message is itemised with ₹1,230 total")
    check("Optional Repairs" in wa["message"] and "General Wash" in wa["message"], "Optional repairs are labelled")
    check(wa["wa_url"].startswith("https://wa.me/919876543210?text="), "wa.me link uses 91 + 10-digit phone")
    check("₹1,230" in unquote(parse_qs(urlparse(wa["wa_url"]).query)["text"][0]), "wa.me text decodes to the message")

    # 7 ------------------------------------------------------------------ approval gate
    step("7. Mechanic assignment is locked until customer approval")
    mech = min(mechanics, key=lambda m: m["active_jobs"])
    r = call("POST", f"/api/job-cards/{job1['id']}/assign", json={"mechanic_id": mech["id"]})
    check(r.status_code == 400, f"Assigning an unapproved job card is rejected with 400 ({r.json().get('detail', '')[:60]}...)")
    r = call("POST", f"/api/job-cards/{ijob['id']}/assign", json={"mechanic_id": mech["id"]})
    check(r.status_code == 400, "Assigning the (unapproved) inspection job card is also rejected")

    # 8 ------------------------------------------------------------------ customer approval
    step("8. Customer approval: skip optional General Wash, approve the rest")
    wash = next(i for i in job1["line_items"] if i["part_name"] == "General Wash")
    check(wash["is_optional"] is True, "General Wash is optional by default")
    r = call("POST", f"/api/job-cards/{job1['id']}/customer-action",
             json={"action": "approve", "optional_selection": {wash["item_id"]: False}})
    check(r.status_code == 200, "POST /customer-action approve -> 200")
    approved = r.json()
    check(approved["approval_status"] == "Partially Approved", "Approval status = Partially Approved")
    check(approved["approved_total"] == 1110, f"Approved total = ₹{approved['approved_total']:,} (₹1,230 - ₹120 wash)")
    # rejecting another job blocks assignment
    r = call("POST", f"/api/job-cards/{jobs[1]['id']}/customer-action", json={"action": "reject", "remark": "Too costly"})
    check(r.status_code == 200 and r.json()["approval_status"] == "Rejected", "Reject / Discuss recorded for sample 2")
    r = call("POST", f"/api/job-cards/{jobs[1]['id']}/assign", json={"mechanic_id": mech["id"]})
    check(r.status_code == 400, "Rejected job card cannot be assigned")

    # 9 ------------------------------------------------------------------ assignment
    step("9. Supervisor assigns a mechanic -> On Ramp")
    r = call("POST", f"/api/job-cards/{job1['id']}/assign", json={"mechanic_id": mech["id"]})
    check(r.status_code == 200, "POST /assign -> 200 after approval")
    onramp = r.json()
    check(onramp["status"] == "On Ramp" and onramp["assigned_mechanic_name"] == mech["name"],
          f"Status On Ramp, mechanic {onramp['assigned_mechanic_name']}")
    mine = call("GET", "/api/job-cards", params={"mechanic_id": mech["id"], "status": "On Ramp"}).json()
    check(any(j["id"] == job1["id"] for j in mine), "Mechanic dashboard query returns the assigned bike")
    after = next(m for m in call("GET", "/api/mechanics").json() if m["id"] == mech["id"])
    check(after["active_jobs"] == mech["active_jobs"] + 1, "Mechanic live On Ramp count increased")
    r = call("PATCH", f"/api/job-cards/{job1['id']}/status", json={"status": "On Ramp"})
    check(r.status_code == 200 and r.json()["repair_stage"] == "In Progress", "Mark In Progress (On Ramp)")

    # 10 ----------------------------------------------------------------- revised estimate
    step("10. Mid-repair revised estimate (needs customer approval)")
    r = call("POST", f"/api/job-cards/{job1['id']}/revised-estimate",
             json={"reason": "Chain found very loose", "items": [{"part_name": "Chain Adjustment & Lube", "unit_price": 150}]})
    check(r.status_code == 201, "POST /revised-estimate -> 201")
    rev = r.json()
    check(rev["approval_status"] == "Revision Pending", "Approval status = Revision Pending")
    check(rev["revision_history"][-1]["previous_total"] == 1110 and rev["revision_history"][-1]["revised_total"] == 1260,
          "Revision: ₹1,110 previous + ₹150 new = ₹1,260")
    check(rev["approved_total"] == 1110, "Final bill unchanged until the customer approves")
    wa_rev = call("GET", f"/api/job-cards/{job1['id']}/whatsapp-preview").json()
    check(wa_rev["kind"] == "revised" and "REVISED TOTAL: ₹1,260" in wa_rev["message"], "WhatsApp revised estimate preview")
    r = call("PATCH", f"/api/job-cards/{job1['id']}/status", json={"status": "Ready for Delivery"})
    check(r.status_code == 400, "Cannot mark Ready while a revision awaits approval")
    r = call("POST", f"/api/job-cards/{job1['id']}/revised-estimate/action", json={"action": "approve"})
    check(r.status_code == 200 and r.json()["approved_total"] == 1260, "Revised estimate approved -> approved total ₹1,260")
    check(r.json()["approval_status"] == "Partially Approved", "Approval status restored after revision")

    # 11 ----------------------------------------------------------------- ready / delivered
    step("11. Mechanic: Ready for Delivery -> Delivered")
    r = call("PATCH", f"/api/job-cards/{job1['id']}/status", json={"status": "Ready for Delivery"})
    check(r.status_code == 200, "PATCH status Ready for Delivery -> 200")
    ready = r.json()
    check(ready["status"] == "Ready for Delivery" and ready["final_cost"] == 1260 and ready["completed_at"],
          f"Final cost recorded = ₹{ready['final_cost']:,} with completed_at timestamp")
    r = call("PATCH", f"/api/job-cards/{job1['id']}/status", json={"status": "Delivered"})
    check(r.status_code == 200 and r.json()["status"] == "Delivered", "Marked Delivered")

    # 12 ----------------------------------------------------------------- history
    step("12. Cloud vehicle service history")
    r = call("GET", "/api/history/search", params={"q": "AP05 CX 4412"})
    check(r.status_code == 200, "GET /api/history/search?q=AP05 CX 4412 -> 200")
    hist = r.json()
    veh = next((v for v in hist["vehicles"] if v["registration_number"] == "AP05 CX 4412"), None)
    check(veh is not None, "Vehicle AP05 CX 4412 found in history")
    visit = next((v for v in (veh or {}).get("visits", []) if v["id"] == job1["id"]), None)
    check(visit is not None and visit["estimated_total"] == 1230 and visit["final_cost"] == 1260,
          "Visit shows estimated ₹1,230 vs final ₹1,260")
    check(call("GET", "/api/history/search", params={"q": "ap05cx4412"}).json()["count"] >= 1, "Search tolerates 'ap05cx4412'")
    check(any(v["registration_number"] == "AP05 CX 4412" for v in call("GET", "/api/history/search", params={"q": "ramesh"}).json()["vehicles"]),
          "Search by customer name 'ramesh'")
    insp_hist = call("GET", "/api/history/search", params={"q": "AP05 AB 1234"}).json()
    check(any(v["inspections"] for v in insp_hist["vehicles"]), "Inspection reports appear in history")

    # extra: add part
    step("13. Spare-parts catalogue insert")
    code = f"TEST_{int(time.time())}"
    r = call("POST", "/api/parts", json={"part_code": code, "name": "Test Mirror", "price": 199, "keywords": ["test mirror"]})
    check(r.status_code == 201, "POST /api/parts -> 201")
    check(call("POST", "/api/parts", json={"part_code": code, "name": "Dup", "price": 1}).status_code == 409, "Duplicate part code -> 409")

    # 14 ----------------------------------------------------------------- NLU order-independent parsing + WhatsApp Business automation
    step("14. Order-independent NLU parsing + WhatsApp Business APPROVE / DISCUSS customize flow")
    r = call("POST", "/api/voice/preview", json={
        "transcript": "customer name as Hemanth, mobile number is 987 654 3210, Activa 5G, AP05 CX 4412, engine oil change"
    })
    check(r.status_code == 200, "POST /api/voice/preview -> 200")
    prev = r.json()
    check(prev["customer_name"] == "Hemanth", f"NLU parsed customer_name = {prev['customer_name']!r}")
    check(prev["customer_phone"] == "9876543210", f"NLU parsed customer_phone = {prev['customer_phone']!r}")
    check(prev["bike_model"] == "Activa 5G" and prev["registration_number"] == "AP05 CX 4412", "NLU parsed bike & reg")

    r = call("POST", "/api/voice/parse", json={
        "transcript": "mobile number as 9876543210 customer name as Hemanth pulsar 150 KA01 XY 9988 engine oil change",
        "source": "voice_dashboard",
    })
    check(r.status_code == 201, "POST /api/voice/parse (reversed order) -> 201")
    hjob = r.json()
    check(hjob["customer_name"] == "Hemanth" and hjob["customer_phone"] == "9876543210",
          f"Reversed order parsed cleanly: {hjob['customer_name']} / {hjob['customer_phone']}")

    # Send automated WhatsApp estimate & simulate DISCUSS -> custom issue ₹1,000 -> auto-approve -> final price
    r = call("POST", f"/api/job-cards/{hjob['id']}/whatsapp-send")
    check(r.status_code == 200 and r.json()["job"]["whatsapp_status"] == "Estimate Sent", "Automated WhatsApp estimate sent")
    r = call("POST", f"/api/job-cards/{hjob['id']}/whatsapp-reply", json={"message": "DISCUSS"})
    check(r.status_code == 200 and r.json()["intent"] == "discuss", "DISCUSS reply triggers automated customize form link")
    keep = [i["item_id"] for i in hjob["line_items"]]
    r = call("POST", f"/api/job-cards/{hjob['id']}/customer-customize", json={
        "keep_item_ids": keep,
        "added_part_codes": [],
        "custom_issues": ["Rear shock absorber squeak"],
        "auto_approve": False,
    })
    check(r.status_code == 200, "Customer customize form updates job card")
    cjob = r.json()["job"]
    custom_it = next((i for i in cjob["line_items"] if i.get("is_custom_customer_issue")), None)
    check(custom_it is not None and custom_it["unit_price"] == 1000, "Custom unlisted issue added at ₹1,000 base price")
    r = call("POST", f"/api/job-cards/{hjob['id']}/whatsapp-reply", json={"message": "APPROVE"})
    check(r.status_code == 200 and r.json()["job"]["approval_status"] == "Approved",
          "APPROVE reply auto-approves updated estimate & unlocks mechanic assignment")
    r = call("POST", f"/api/job-cards/{hjob['id']}/assign", json={"mechanic_id": mech["id"]})
    check(r.status_code == 200 and r.json()["status"] == "On Ramp", "Assigned to mechanic after automated WhatsApp approval")
    r = call("PATCH", f"/api/job-cards/{hjob['id']}/final-prices", json={"item_prices": {custom_it["item_id"]: 1350}})
    check(r.status_code == 200, "Mechanic updated custom item actual final price to ₹1,350")
    updated_custom = next(i for i in r.json()["line_items"] if i["item_id"] == custom_it["item_id"])
    check(updated_custom["unit_price"] == 1350 and not updated_custom["needs_final_mechanic_pricing"],
          "Final estimation receipt price updated from ₹1,000 base to ₹1,350 actual")

    print("\n" + "=" * 60)
    if FAILED:
        print(f"❌ {len(FAILED)} check(s) FAILED, {PASSED} passed:")
        for f in FAILED:
            print(f"   - {f}")
        return 1
    print(f"🎉 ALL {PASSED} CHECKS PASSED - the full GarageBol workflow works end-to-end on MongoDB Atlas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
