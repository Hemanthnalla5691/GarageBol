# 🏍️ GarageBol – Voice-based Two-Wheeler Service Management

Mobile-first, voice-driven job cards, itemised ₹ estimates, WhatsApp customer approval, mechanic
tracking and cloud service history for independent mechanics, multi-mechanic garages and two-wheeler
showroom service centres in India.

| Layer | Technology |
|---|---|
| Frontend | **Streamlit** (mobile-first CSS, Web Speech API voice capture, speech read-back) |
| Backend | **FastAPI** + Uvicorn (REST API, deterministic NLP parser, pricing engine, WhatsApp formatter, workflow state machine) |
| Database | **MongoDB Atlas (cloud) only** – `mongodb+srv://` via `pymongo`, `dnspython`, `certifi` |

> No SQLite, no JSON files, no browser `localStorage`, no local MongoDB. Every state change is stored in Atlas.

---

## 1. Requirements

* Python **3.10 – 3.12**
* A free MongoDB Atlas account (no credit card needed for the M0 tier)
* Chrome or Edge for voice input (Safari/Firefox: use the typed-text box and the sample buttons)

---

## 2. MongoDB Atlas cloud setup (≈5 minutes)

1. Open <https://www.mongodb.com/products/platform/atlas-database> and **sign up / log in**.
2. **Create a free cluster** – choose **M0 (Free)**, any provider/region (e.g. AWS Mumbai `ap-south-1`), click *Create*.
3. **Database Access → Add New Database User**
   * Authentication: *Password*. Pick a username (e.g. `garagebol`) and a password.
   * Tip: use letters and digits only; special characters (`@ : / ? # %`) must be URL-encoded in the connection string.
   * Built-in role: *Read and write to any database* → *Add User*.
4. **Network Access → Add IP Address**
   * Click **Add Current IP Address**, *or* for development enter `0.0.0.0/0` (“Allow access from anywhere”) → *Confirm*.
   * Wait until the status shows **Active**.
5. **Database → Connect → Drivers** (Python). Copy the connection string; it looks like
   `mongodb+srv://garagebol:<password>@cluster0.abcde.mongodb.net/?retryWrites=true&w=majority&appName=Cluster0`
6. Replace `<password>` with the real password (**remove the `<` `>` brackets**) and paste it into `.env` (step 3 below).

The database `garagebol_db` and its collections (`spare_parts`, `job_cards`, `inspections`, `mechanics`, `counters`)
and indexes are created automatically on first start.

---

## 3. Step-by-step execution

### Option A: Docker Compose (Recommended — zero setup on a fresh clone)

```bash
git clone <repo-url> garagebol
cd garagebol
docker compose up --build
```

That starts **MongoDB**, **FastAPI** (`http://localhost:8000`), and **Streamlit** (`http://localhost:8501`) with automatic seeding.
To connect to **MongoDB Atlas** instead of the bundled MongoDB container, copy `.env.example` to `.env`, set `MONGODB_URI`, and run `docker compose up --build`.

### Option B: Windows (PowerShell)

```powershell
cd garagebol
python -m venv venv
venv\Scripts\Activate.ps1          # CMD: venv\Scripts\activate.bat
pip install -r requirements.txt
copy .env.example .env
notepad .env                        # paste your MONGODB_URI, save
python run_garagebol.py
```
If PowerShell blocks the activate script: `Set-ExecutionPolicy -Scope Process Bypass`.

### macOS / Linux

```bash
cd garagebol
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env                           # paste your MONGODB_URI, save
python run_garagebol.py
```

`run_garagebol.py` checks `.env`, pings Atlas, seeds the catalogue + mechanics, starts FastAPI on
`http://127.0.0.1:8000`, waits for `/health`, starts Streamlit on `http://localhost:8501`, opens your browser,
and shuts both down cleanly on **Ctrl+C**.

### Manual two-terminal alternative

```bash
# terminal 1 (venv active, inside garagebol/)
python -m backend.seed_db                                      # optional: seeds Atlas
uvicorn backend.main:app --host 127.0.0.1 --port 8000

# terminal 2
streamlit run frontend/app.py --server.port 8501
```

### Automated end-to-end verification (needs the backend running)

```bash
python tests/verify_workflow.py
```
Checks `/health` (Atlas ping), the 3 dashboard samples, the showroom sample, amber quick-price ₹300, WhatsApp
preview, optional-item toggle + approval, assignment lock (HTTP 400), mid-repair revision + approval,
Ready for Delivery / Delivered and cloud history search for `AP05 CX 4412`. Exit code `0` = all passed.
It adds demo job cards to your Atlas database each run.

### Rebuild the ZIP

```bash
python build_zip.py          # creates ../garagebol_project.zip (without .env, venv, __pycache__)
```

---

## 4. Project structure

```text
garagebol/
├── .env.example  requirements.txt  README.md  run_garagebol.py  build_zip.py
├── backend/
│   ├── config.py  database.py  models.py  nlp_parser.py  pricing_engine.py
│   ├── whatsapp_utils.py  seed_db.py  main.py
│   └── routes/  job_cards.py  inspections.py  parts.py  mechanics.py  history.py
├── frontend/
│   ├── app.py  api_client.py
│   ├── components/  styles.py  ui.py (shared helpers)  voice_component.py  tts_component.py
│   └── views/  dashboard.py  inspection.py  estimate_approval.py  mechanic_view.py  service_history.py
└── tests/verify_workflow.py
```

## 5. Key behaviours

* **Voice → job card:** Web Speech API (en-IN, hi-IN, te-IN, ta-IN) → editable transcript → the orange
  *Create Digital Job Card* button calls `POST {API_BASE_URL}/api/voice/parse` **directly from the browser** (CORS enabled).
  Then tap *🔄 Refresh & Open Latest Job Card*. A typed-text fallback and 3 one-tap samples work without a microphone.
* **Parser:** deterministic regex/dictionary – Indian registration numbers (`AP05 CX 4412`), 60+ bike models,
  customer name, spare parts from Atlas keywords (English/Hinglish/Hindi/Telugu/Tamil), Standard (₹300) or Full-service (₹500) labour.
* **Amber “Needs Inspection / Quick Price”:** unclear symptoms (noise, leaks, vibration, loose/tight, starting problem…) start at ₹0
  with `₹150 / ₹300 / ₹500` chips. Items are **never** pre-marked *confirmed fault* – the advisor/mechanic ticks it.
* **Approval gate:** mechanic assignment returns HTTP 400 until the customer taps **Approve Work**. Rejected estimates stay in *Waiting Approval*
  (badge “Rejected – Discuss”) so the advisor can edit and resend.
* **Revised estimates:** only while *On Ramp*. Extra items wait in `revision_history` and enter the bill only after the customer approves.
* **Money:** every price is shown as `₹` with Indian grouping (₹1,230, ₹1,23,456); timestamps are IST.
* **Editing the catalogue:** change prices/keywords in Atlas (`spare_parts`) or via `POST /api/parts`. Re-seeding never overwrites your edits.

## 6. API (interactive docs at <http://127.0.0.1:8000/docs>)

`GET /health` · `POST /api/voice/parse` · `GET /api/job-cards` · `GET /api/job-cards/{id}` · `PUT …/estimate` ·
`GET …/whatsapp-preview` · `POST …/customer-action` · `POST …/revised-estimate` · `POST …/revised-estimate/action` ·
`POST …/assign` · `PATCH …/status` · `PATCH …/fault` · `POST|GET /api/inspections` · `GET|POST /api/parts` ·
`GET /api/mechanics` · `GET /api/history/search?q=`

## 7. Troubleshooting

| Symptom | Cause → Fix |
|---|---|
| `TLS/SSL handshake … failed`, `ServerSelectionTimeoutError`, “Timed out” | Your IP isn’t allowed. Atlas → **Network Access** → add your IP or `0.0.0.0/0`, wait until *Active*. Then `pip install -U certifi`; check the PC clock/date. |
| `bad auth` / “rejected the username/password” | Wrong database-user password. Re-check **Database Access**; URL-encode special characters (`@`→`%40`, `#`→`%23`). |
| “MONGODB_URI still contains placeholders” | Replace `<username>`/`<password>`/`<cluster>` and remove the angle brackets. |
| `DNS … SRV lookup failed` | No internet / VPN or DNS blocking. `pip install dnspython`, try another network. |
| Streamlit shows “Backend not reachable” | Start the API (`python run_garagebol.py`). Check nothing else uses port 8000/8501. |
| Mic button disabled / “not supported” | Use **Chrome or Edge**. Safari/Firefox: use the typed box or samples. |
| “Microphone permission is blocked” | Click the 🔒 icon in the address bar → allow Microphone → reload. Use `http://localhost` (not a LAN IP) or HTTPS. |
| Speech error “network” | Chrome’s recogniser needs internet. |
| Voice “Create Digital Job Card” says *Failed to fetch* | The browser can’t reach `API_BASE_URL`. Same PC: keep `http://127.0.0.1:8000`. Phone on Wi-Fi: set `API_BASE_URL=http://<PC-LAN-IP>:8000`, run uvicorn with `--host 0.0.0.0`, and open the UI via the LAN IP (mic then needs HTTPS). |
| No “Read Total Aloud” voice | Browser lacks an en-IN voice → use **🔈 Play Audio (server voice)** (gTTS, needs internet). |
| `pip install` fails on Python 3.13+ | Use Python 3.10–3.12. |

## 8. Demo walkthrough (all 10 workflow stages, ~5 minutes)

1. **Voice input** – Dashboard → *Tap to Speak Job Card* (or press **▶ Use Sample 1**: Activa 5G, AP05 CX 4412, Ramesh…).
2. **NLP + parts lookup** – a job card appears with Engine Oil ₹380, Rear Brake Shoe ₹240, Clutch Cable ₹190, General Wash ₹120 (optional) and Standard Labour ₹300 = **₹1,230**.
3. **Job card & inspection report** – open the **🔍 Inspection** tab → *Use Sample Inspection*: an inspection report plus a linked job card with three amber items is saved with an IST timestamp.
4. **Advisor verification** – **📋 Estimate** → open the inspection’s job card, tap **₹300** on an amber item, tick *Confirmed Mechanical Fault*, mark/unmark *Optional*, add a custom part.
5. **Audio read-back** – tap **🔊 Read Total Aloud** (or the server-voice button) – vehicle, customer, item count and ₹ total are spoken.
6. **WhatsApp + approval** – review the green WhatsApp bubble, tap *Open in WhatsApp*; in *Customer Approval* switch off *General Wash* → **✅ Approve Work** (Approved total ₹1,110, “Partially Approved”). Try **❌ Reject** on another card to see the lock.
7. **Mechanic assignment** – **🔧 Mechanic → Supervisor Assignment**: unapproved cards are locked; pick a mechanic → *Assign Mechanic & Move to Ramp*.
8. **Revised estimate** – open the On-Ramp bike in **📋 Estimate** → *Report Extra Problem & Send Revised Estimate* (e.g. “Chain very loose”, ₹150) → revised WhatsApp preview → **Approve Revised Estimate** (₹1,110 → ₹1,260).
9. **Mechanic dashboard** – *Mechanic Dashboard*: only approved items (skipped ones struck through) → *Mark In Progress* → *Mark Ready for Delivery* (final ₹ recorded) → *Mark Delivered*.
10. **Cloud history** – **📚 History** → search `AP05 CX 4412` or `Ramesh`: dates, job card, confirmed faults, parts, mechanic, estimated vs final ₹, itemised bill, revision log.

## 9. Security note

Do not commit `.env`. For production, restrict Atlas *Network Access* to your server’s IP, use a dedicated database
user, put the API behind HTTPS, and tighten `allow_origins` in `backend/main.py`.
