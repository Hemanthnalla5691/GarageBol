"""Audio readback: browser SpeechSynthesis (en-IN) + server-side gTTS MP3 fallback."""
from __future__ import annotations

import io
import json

import streamlit as st
import streamlit.components.v1 as components

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
         "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _below_100(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + (f" {_ONES[n % 10]}" if n % 10 else "")


def _below_1000(n: int) -> str:
    out = []
    if n >= 100:
        out.append(f"{_ONES[n // 100]} hundred")
        n %= 100
    if n:
        out.append(_below_100(n))
    return " ".join(out)


def amount_in_words(n: int) -> str:
    """Indian-system words: 123456 -> 'one lakh twenty three thousand four hundred fifty six'."""
    n = int(n)
    if n == 0:
        return "zero"
    parts = []
    for value, name in ((10_000_000, "crore"), (100_000, "lakh"), (1000, "thousand")):
        if n >= value:
            parts.append(f"{_below_100(n // value)} {name}")
            n %= value
    if n:
        parts.append(_below_1000(n))
    return " ".join(parts)


def readback_text(job: dict) -> str:
    """Sentence read to the customer before the estimate is sent."""
    revision = next((r for r in reversed(job.get("revision_history", [])) if r.get("status") == "Pending"), None)
    if revision:
        total, label = revision["revised_total"], "revised total"
        count = len(job["line_items"]) + len(revision["added_items"])
    elif job.get("approval_status") in ("Approved", "Partially Approved"):
        total, label = job["approved_total"], "approved total"
        count = sum(1 for i in job["line_items"] if i.get("customer_approved"))
    else:
        total, label = job["estimated_total"], "total estimate"
        count = len(job["line_items"])
    reg = " ".join(job["registration_number"].replace(" ", ""))
    return (
        f"Vehicle {job['bike_model']}, registration number {reg}, customer {job['customer_name']}. "
        f"{count} items. The {label} is {amount_in_words(total)} rupees."
    )


def render_read_aloud(job: dict) -> None:
    """Show the 'Read Total Aloud' buttons (browser voice + server MP3 fallback)."""
    text = readback_text(job)
    html = """
    <style>
      body{margin:0;font-family:-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
      .row{display:flex;gap:8px;flex-wrap:wrap}
      button{flex:1 1 220px;min-height:56px;font-size:16px;font-weight:700;border-radius:10px;border:2px solid #FF5722;background:#FF5722;color:#fff;cursor:pointer}
      button.ghost{background:#fff;color:#1E2128;border-color:#1E2128}
      .t{margin-top:8px;font-size:14px;color:#334155;background:#fff;border:1px solid #CBD5E1;border-radius:10px;padding:8px}
      .n{margin-top:6px;font-size:13px;color:#B45309}
    </style>
    <div class="row">
      <button id="speak" type="button">🔊 Read Total Aloud</button>
      <button id="stop" class="ghost" type="button">⏹️ Stop</button>
    </div>
    <div class="t" id="t"></div><div class="n" id="n"></div>
    <script>
      const TEXT = __TEXT__;
      document.getElementById("t").textContent = "🗣️ " + TEXT;
      const note = document.getElementById("n");
      function pick(){const v=speechSynthesis.getVoices();
        return v.find(x=>x.lang==="en-IN")||v.find(x=>/^en[-_]IN/i.test(x.lang))||v.find(x=>/^en/i.test(x.lang))||null;}
      document.getElementById("speak").onclick=function(){
        if(!("speechSynthesis" in window)){note.textContent="This browser has no built-in voice. Use the server audio button below.";return;}
        speechSynthesis.cancel();
        const u=new SpeechSynthesisUtterance(TEXT);u.lang="en-IN";u.rate=0.9;
        const v=pick();if(v){u.voice=v;}else{note.textContent="No English-India voice installed - using the default voice. The server audio button below always works.";}
        speechSynthesis.speak(u);};
      document.getElementById("stop").onclick=function(){if("speechSynthesis" in window)speechSynthesis.cancel();};
      if("speechSynthesis" in window){speechSynthesis.getVoices();speechSynthesis.onvoiceschanged=function(){};}
    </script>
    """.replace("__TEXT__", json.dumps(text))
    components.html(html, height=150)

    if st.button("🔈 Play Audio (server voice - works on any phone)", key=f"gtts_{job['id']}"):
        try:
            from gtts import gTTS

            with st.spinner("Preparing audio..."):
                buffer = io.BytesIO()
                gTTS(text=text, lang="en", tld="co.in").write_to_fp(buffer)
            st.audio(buffer.getvalue(), format="audio/mp3", autoplay=True)
        except Exception as exc:  # network / gTTS failures must never crash the page
            st.warning(f"Server audio is unavailable right now ({exc}). Use the 🔊 button above.", icon="⚠️")
