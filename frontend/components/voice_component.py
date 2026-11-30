"""Voice capture component: Web Speech API + live NLU preview + direct ``fetch()`` bridge to FastAPI.

The HTML/JS runs inside a Streamlit iframe in the user's browser.  It records speech
(English, Hindi/Hinglish, Telugu, Tamil), shows an editable transcript, previews the
extracted NLU slots (customer name, mobile number, bike model, reg plate, issues),
and POSTs directly to the FastAPI backend (CORS is enabled there).
"""
from __future__ import annotations

import json

import streamlit.components.v1 as components

_TEMPLATE = r"""
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, "Segoe UI", Roboto, "Noto Sans", Arial, sans-serif; color: #111827; }
  .wrap { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 14px; padding: 14px; }
  label { font-size: 14px; font-weight: 700; color: #1E2128; display: block; margin: 8px 0 4px; }
  select, textarea, input[type=text] {
    width: 100%; font-size: 16px; padding: 10px; border: 2px solid #CBD5E1; border-radius: 10px; background: #fff; color: #111827;
    font-family: inherit;
  }
  select, input[type=text] { min-height: 46px; }
  textarea { min-height: 92px; resize: vertical; }
  .btn {
    width: 100%; min-height: 54px; font-size: 16px; font-weight: 700; border-radius: 10px; border: 2px solid #FF5722;
    background: #FF5722; color: #fff; cursor: pointer; margin-top: 10px; padding: 8px 12px;
  }
  .btn:hover { background: #E64A19; border-color: #E64A19; }
  .btn.big { min-height: 62px; font-size: 18px; }
  .btn.listening { background: #B91C1C; border-color: #B91C1C; animation: pulse 1.1s infinite; }
  .btn.ghost { background: #F8FAFC; color: #1E2128; border-color: #CBD5E1; min-height: 42px; font-size: 14px; }
  .btn.ghost:hover { background: #E2E8F0; border-color: #94A3B8; }
  .btn:disabled { opacity: .55; cursor: not-allowed; }
  @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(185,28,28,.5);} 70% { box-shadow: 0 0 0 14px rgba(185,28,28,0);} 100% { box-shadow: 0 0 0 0 rgba(185,28,28,0);} }
  .status { font-size: 14px; margin-top: 8px; color: #475569; min-height: 20px; }
  .preview {
    margin-top: 10px; background: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 10px; padding: 10px; display: none;
  }
  .preview.show { display: block; }
  .preview-title { font-size: 12px; font-weight: 800; color: #475569; text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 6px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { background: #fff; border: 1px solid #CBD5E1; border-radius: 999px; padding: 4px 10px; font-size: 13px; font-weight: 600; color: #1E2128; }
  .chip.ok { background: #DCFCE7; border-color: #86EFAC; color: #1B5E20; }
  .msg { margin-top: 10px; border-radius: 12px; padding: 12px; font-size: 15px; line-height: 1.45; border: 2px solid; display: none; }
  .msg.ok { background: #DCFCE7; color: #1B5E20; border-color: #86EFAC; display: block; }
  .msg.err { background: #FEE2E2; color: #7F1D1D; border-color: #FCA5A5; display: block; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  @media (max-width: 520px) { .grid { grid-template-columns: 1fr; } }
</style>

<div class="wrap">
  <label for="lang">🌐 Language / भाषा / భాష / மொழி</label>
  <select id="lang">
    <option value="en-IN">English (en-IN)</option>
    <option value="hi-IN">हिन्दी / Hinglish (hi-IN)</option>
    <option value="te-IN">తెలుగు (te-IN)</option>
    <option value="ta-IN">தமிழ் (ta-IN)</option>
  </select>

  <button id="mic" class="btn big" type="button">__MIC_LABEL__</button>
  <div id="status" class="status"></div>

  <label for="tx">📝 What the app heard (speak in any order or edit below)</label>
  <textarea id="tx" placeholder="__PLACEHOLDER__"></textarea>

  <button id="previewBtn" class="btn ghost" type="button">🧠 Preview NLU Extracted Fields</button>
  <div id="preview" class="preview">
    <div class="preview-title">Extracted by GarageBol NLU Model</div>
    <div id="previewChips" class="chips"></div>
  </div>

  __EXTRA_FIELDS__

  <button id="create" class="btn" type="button">__CREATE_LABEL__</button>
  <div id="msg" class="msg"></div>
</div>

<script>
(function () {
  const API_BASE_URL = __API__;
  const MODE = __MODE__;
  const $ = (id) => document.getElementById(id);
  const mic = $("mic"), tx = $("tx"), statusEl = $("status"), msg = $("msg"),
        createBtn = $("create"), langSel = $("lang"), previewBtn = $("previewBtn"),
        previewEl = $("preview"), previewChips = $("previewChips");
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const isMobile = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
  let rec = null, listening = false, baseText = "", finalText = "", debounceTimer = null;

  const inr = (n) => "₹" + new Intl.NumberFormat("en-IN").format(Math.round(n || 0));
  function setStatus(t) { statusEl.textContent = t || ""; }
  function show(kind, html) { msg.className = "msg " + kind; msg.innerHTML = html; }
  function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
  function detailText(d) {
    if (!d) return "";
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return d.map((e) => (e.msg || JSON.stringify(e))).join("; ");
    return JSON.stringify(d);
  }

  async function runPreview() {
    const transcript = tx.value.trim();
    if (transcript.length < 3) { previewEl.classList.remove("show"); return; }
    try {
      const payload = { transcript: transcript, source: MODE === "inspection" ? "showroom_inspection" : "voice_dashboard" };
      const cn = $("customer_name"), cp = $("customer_phone");
      if (cn && cn.value.trim()) payload.customer_name = cn.value.trim();
      if (cp && cp.value.trim()) payload.customer_phone = cp.value.trim();
      const resp = await fetch(API_BASE_URL + "/api/voice/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      if (!resp.ok) return;
      const d = await resp.json();
      const chips = [
        '<span class="chip ' + (d.customer_name !== "Walk-in Customer" ? "ok" : "") + '">👤 ' + esc(d.customer_name) + '</span>',
        '<span class="chip ' + (d.customer_phone ? "ok" : "") + '">📱 ' + esc(d.customer_phone || "No phone") + '</span>',
        '<span class="chip ' + (d.bike_model !== "Unknown Bike" ? "ok" : "") + '">🏍️ ' + esc(d.bike_model) + '</span>',
        '<span class="chip ' + (d.registration_number !== "UNKNOWN" ? "ok" : "") + '">🪪 ' + esc(d.registration_number) + '</span>',
        '<span class="chip">💰 Est. ' + inr(d.estimated_total) + '</span>'
      ];
      if (d.reported_issues && d.reported_issues.length) {
        chips.push('<span class="chip">🔧 ' + esc(d.reported_issues.join(", ")) + '</span>');
      }
      previewChips.innerHTML = chips.join("");
      previewEl.classList.add("show");
    } catch (_) {}
  }

  tx.addEventListener("input", function () {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(runPreview, 450);
  });
  previewBtn.addEventListener("click", runPreview);

  if (!SR) {
    mic.disabled = true;
    setStatus("⚠️ Voice recognition is not supported in this browser. Use Chrome/Edge, or type / paste the text below.");
  } else {
    setStatus("Tap the orange button, allow the microphone and speak in any order.");
  }

  function stopListening() {
    listening = false;
    mic.classList.remove("listening");
    mic.textContent = __MIC_LABEL_JS__;
  }

  mic.addEventListener("click", function () {
    if (!SR) return;
    if (listening && rec) { rec.stop(); return; }
    rec = new SR();
    rec.lang = langSel.value;
    rec.interimResults = true;
    rec.continuous = !isMobile;
    rec.maxAlternatives = 1;
    baseText = tx.value.trim();
    finalText = "";
    rec.onstart = function () {
      listening = true;
      mic.classList.add("listening");
      mic.textContent = "⏹️ Listening... tap to stop";
      setStatus("🎧 Listening in " + langSel.options[langSel.selectedIndex].text + " ...");
    };
    rec.onresult = function (e) {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) finalText += t + " "; else interim += t;
      }
      tx.value = (baseText ? baseText + " " : "") + (finalText + interim).trim();
    };
    rec.onerror = function (e) {
      const map = {
        "not-allowed": "Microphone permission is blocked. Click the 🔒 icon in the address bar and allow the microphone.",
        "service-not-allowed": "The browser blocked speech recognition. Use Chrome/Edge over http://localhost or https.",
        "no-speech": "No speech heard - tap the button and try again.",
        "audio-capture": "No microphone found on this device.",
        "network": "Speech recognition needs an internet connection (Chrome sends audio to Google).",
        "language-not-supported": "This language is not supported by your browser."
      };
      setStatus("⚠️ " + (map[e.error] || ("Speech error: " + e.error)));
    };
    rec.onend = function () {
      stopListening();
      if (tx.value.trim()) {
        setStatus("✅ Check the extracted fields below, then tap the orange button.");
        runPreview();
      }
    };
    try { rec.start(); } catch (err) { setStatus("⚠️ Could not start the microphone: " + err.message); }
  });

  createBtn.addEventListener("click", async function () {
    const transcript = tx.value.trim();
    if (transcript.length < 3) { show("err", "Please speak or type the vehicle details first."); return; }
    if (listening && rec) rec.stop();
    createBtn.disabled = true;
    const original = createBtn.textContent;
    createBtn.textContent = "Saving to MongoDB ...";
    msg.className = "msg";
    try {
      let url, payload;
      if (MODE === "inspection") {
        url = API_BASE_URL + "/api/inspections";
        payload = { transcript: transcript };
        ["inspector_name", "bike_model", "customer_name", "customer_phone"].forEach(function (k) {
          const el = $(k); if (el && el.value.trim()) payload[k] = el.value.trim();
        });
      } else {
        url = API_BASE_URL + "/api/voice/parse";
        payload = { transcript: transcript, source: "voice_dashboard" };
        ["customer_name", "customer_phone"].forEach(function (k) {
          const el = $(k); if (el && el.value.trim()) payload[k] = el.value.trim();
        });
      }
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      let data = {};
      try { data = await response.json(); } catch (_) {}
      if (!response.ok) throw new Error(detailText(data.detail) || ("HTTP " + response.status));

      if (MODE === "inspection") {
        const job = data.job_card || {};
        show("ok", "✅ <b>Inspection " + esc(data.inspection_code) + "</b> saved with " + (data.structured_findings || []).length +
          " findings.<br>Digital Job Card <b>" + esc(job.job_card_number) + "</b> created (" + esc(job.bike_model) + " " + esc(job.registration_number) +
          ") - estimate " + inr(job.estimated_total) + ".<br>Now tap <b>🔄 Refresh &amp; Open Latest Report</b> below.");
      } else {
        show("ok", "✅ <b>Job Card " + esc(data.job_card_number) + "</b> created for <b>" + esc(data.bike_model) + "</b> " +
          esc(data.registration_number) + " (" + esc(data.customer_name) + (data.customer_phone ? " · " + esc(data.customer_phone) : "") +
          ").<br>Estimated total: <b>" + inr(data.estimated_total) +
          "</b>.<br>Now tap <b>🔄 Refresh &amp; Open Latest Job Card</b> below.");
      }
      if (navigator.vibrate) navigator.vibrate(180);
      try { window.parent.postMessage({ type: "garagebol:created", mode: MODE, data: data }, "*"); } catch (_) {}
      tx.value = "";
      previewEl.classList.remove("show");
      setStatus("Saved. Speak again to add another.");
    } catch (err) {
      show("err", "❌ " + esc(err.message) + (String(err.message).indexOf("Failed to fetch") >= 0
        ? "<br>Cannot reach the API at <b>" + esc(API_BASE_URL) + "</b>. Make sure the backend is running and API_BASE_URL is reachable from this browser."
        : ""));
    } finally {
      createBtn.disabled = false;
      createBtn.textContent = original;
    }
  });
})();
</script>
"""

_JOB_CARD_FIELDS = """
  <div class="grid">
    <div><label for="customer_name">Customer name override (optional)</label><input id="customer_name" type="text" placeholder="Auto-parsed by NLU model"></div>
    <div><label for="customer_phone">Mobile number override (optional)</label><input id="customer_phone" type="text" inputmode="numeric" placeholder="Auto-parsed 10-digit mobile"></div>
  </div>
"""

_INSPECTION_FIELDS = """
  <div class="grid">
    <div><label for="inspector_name">Inspector name (optional)</label><input id="inspector_name" type="text" placeholder="e.g. Anil"></div>
    <div><label for="bike_model">Bike model (optional)</label><input id="bike_model" type="text" placeholder="e.g. Pulsar 150"></div>
    <div><label for="customer_name">Customer name (optional)</label><input id="customer_name" type="text" placeholder="e.g. Ramesh"></div>
    <div><label for="customer_phone">Phone number (optional)</label><input id="customer_phone" type="text" inputmode="numeric" placeholder="10-digit mobile"></div>
  </div>
"""


def render_voice_component(api_base_url: str, mode: str = "job_card") -> None:
    """Render the voice capture iframe. ``mode`` is ``job_card`` or ``inspection``."""
    if mode == "inspection":
        mic_label = "🎙️ Tap to Speak Inspection Report"
        create_label = "Create Inspection Report & Job Card"
        placeholder = "e.g. AP05 AB 1234, front brake loose, engine making unusual noise, clutch is tight."
        extra, height = _INSPECTION_FIELDS, 820
    else:
        mic_label = "🎙️ Tap to Speak Job Card"
        create_label = "Create Digital Job Card"
        placeholder = "Speak in ANY order: e.g. Customer name as Hemanth, mobile 9876543210, Activa 5G, AP05 CX 4412, engine oil change."
        extra, height = _JOB_CARD_FIELDS, 660
    html = (
        _TEMPLATE.replace("__API__", json.dumps(api_base_url))
        .replace("__MODE__", json.dumps(mode))
        .replace("__MIC_LABEL_JS__", json.dumps(mic_label))
        .replace("__MIC_LABEL__", mic_label)
        .replace("__CREATE_LABEL__", create_label)
        .replace("__PLACEHOLDER__", placeholder)
        .replace("__EXTRA_FIELDS__", extra)
    )
    components.html(html, height=height, scrolling=True)
