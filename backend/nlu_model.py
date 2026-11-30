"""Hybrid NLU Slot-Extraction & Fuzzy Entity Recognition Model for GarageBol.

Provides order-independent entity & slot extraction for:
- ``customer_phone`` (all Indian digit groupings, +91/0 prefixes, and spoken digits)
- ``registration_number`` (all Indian state/UT RTO codes + BH series)
- ``bike_model`` (exact longest-alias match + rapidfuzz typo tolerance)
- ``part_hits`` / ``diag_hits`` (catalogue keywords + fuzzy fallback)
- ``customer_name`` (label-aware + span-masked residual extraction)

Optionally augments extraction with an LLM (Gemini or OpenAI-compatible) when
``GEMINI_API_KEY`` or ``OPENAI_API_KEY`` is configured in the environment.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

import requests
from pydantic import BaseModel, Field

try:
    from rapidfuzz import fuzz
except ImportError:  # pragma: no cover - fallback if rapidfuzz is unavailable
    from difflib import SequenceMatcher

    class _FuzzFallback:
        @staticmethod
        def ratio(a: str, b: str) -> float:
            return SequenceMatcher(None, a, b).ratio() * 100.0

    fuzz = _FuzzFallback()

from backend import config

log = logging.getLogger("garagebol.nlu")

# --------------------------------------------------------------------------- spoken-digit normalizer
_DIGIT_WORDS: dict[str, str] = {
    "zero": "0", "oh": "0", "o": "0", "shunya": "0",
    "one": "1", "ek": "1",
    "two": "2", "to": "2", "too": "2", "do": "2",
    "three": "3", "teen": "3",
    "four": "4", "for": "4", "char": "4",
    "five": "5", "paanch": "5", "panch": "5",
    "six": "6", "chhe": "6",
    "seven": "7", "saat": "7",
    "eight": "8", "aath": "8",
    "nine": "9", "nain": "9", "nau": "9",
}
_MULTIPLIERS = {"double": 2, "triple": 3}

_PHONE_LABEL_RX = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:customer|owner|my|his|her)\s+)?"
    r"(?:mobile|phone|contact|whatsapp|cell|mob|ph)(?:\s*(?:no|num|number))?"
    r"(?:\s*(?:is|as|hai|ka|:|-|=))*\s*",
    re.IGNORECASE,
)

# Matches 10-digit Indian numbers across ANY spacing/hyphens:
# 9876543210, 98765 43210, 987 654 3210, 98-76-54-32-10, +91 98765 43210, 09876543210
_LABELED_PHONE_RX = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:customer|owner|my|his|her)\s+)?"
    r"(?:(?:mobile|phone|contact|whatsapp|cell|mob|ph)(?:\s*(?:no|num|number))?|"
    r"call(?:\s+on)?|number)"
    r"(?:\s*(?:is|as|hai|ka|:|-|=))*"
    r"\s*((?:\+?91[\s\-]?)?0?[6-9](?:[\s\-]*\d){9})(?!\d)",
    re.IGNORECASE,
)
_ANY_PHONE_RX = re.compile(
    r"(?<!\d)(?:\+?91[\s\-]?)?0?([6-9](?:[\s\-]*\d){9})(?!\d)"
)


def normalize_spoken_digits(text: str) -> str:
    """Convert spoken digit runs (e.g. 'nine eight seven ...') into compact digits.

    Only collapses a run when it produces at least 6 digits (or >= 4 digits right
    after a phone/mobile label) so ordinary words like 'two' or 'for' stay untouched.
    """
    tokens = re.findall(r"\S+|\s+", text)
    word_indices = [idx for idx, tok in enumerate(tokens) if not tok.isspace()]
    if not word_indices:
        return text

    out = list(tokens)
    i = 0
    while i < len(word_indices):
        wi = word_indices[i]
        raw = tokens[wi].strip(".,;:!?")
        low = raw.lower()
        # Check if preceded within 3 words by a phone/mobile/number label
        ctx_start = max(0, i - 4)
        ctx = " ".join(tokens[word_indices[k]].lower() for k in range(ctx_start, i))
        near_phone_cue = bool(re.search(r"\b(mobile|phone|contact|whatsapp|mob|number|no)\b", ctx))

        if low in _DIGIT_WORDS or low in _MULTIPLIERS:
            run_end = i
            digits: list[str] = []
            j = i
            while j < len(word_indices):
                w = tokens[word_indices[j]].strip(".,;:!?").lower()
                if w in _MULTIPLIERS and j + 1 < len(word_indices):
                    nxt = tokens[word_indices[j + 1]].strip(".,;:!?").lower()
                    if nxt in _DIGIT_WORDS:
                        digits.append(_DIGIT_WORDS[nxt] * _MULTIPLIERS[w])
                        run_end = j + 1
                        j += 2
                        continue
                    break
                if w in _DIGIT_WORDS:
                    # Skip common ambiguous words unless already inside a multi-digit run or near phone cue
                    if w in ("to", "too", "for", "o") and not digits and not near_phone_cue:
                        break
                    digits.append(_DIGIT_WORDS[w])
                    run_end = j
                    j += 1
                    continue
                if re.fullmatch(r"\d+", w):
                    digits.append(w)
                    run_end = j
                    j += 1
                    continue
                break

            joined = "".join(digits)
            min_len = 4 if near_phone_cue else 7
            if len(joined) >= min_len:
                start_tok = word_indices[i]
                end_tok = word_indices[run_end]
                out[start_tok] = joined
                for k in range(start_tok + 1, end_tok + 1):
                    out[k] = ""
                i = run_end + 1
                continue
        i += 1
    return re.sub(r"\s+", " ", "".join(out)).strip()


def mask_span(text: str, start: int, end: int) -> str:
    """Replace [start:end] with spaces so character indices of remaining text stay valid."""
    if start < 0 or end <= start or start >= len(text):
        return text
    end = min(end, len(text))
    return text[:start] + (" " * (end - start)) + text[end:]


def extract_phone_slot(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Extract a 10-digit Indian mobile number and return (phone, spans_to_mask)."""
    m = _LABELED_PHONE_RX.search(text)
    if m:
        digits = re.sub(r"\D", "", m.group(1))
        if len(digits) > 10:
            digits = digits[-10:]
        if len(digits) == 10 and digits[0] in "6789":
            return digits, [(m.start(), m.end())]

    m = _ANY_PHONE_RX.search(text)
    if m:
        digits = re.sub(r"\D", "", m.group(1))
        if len(digits) == 10 and digits[0] in "6789":
            spans = [(m.start(), m.end())]
            # Also mask an immediately preceding phone label if present
            before = text[: m.start()]
            lm = re.search(
                r"(?:(?:customer|owner|my|his|her)\s+)?(?:mobile|phone|contact|whatsapp|cell|mob|ph)"
                r"(?:\s*(?:no|num|number))?(?:\s*(?:is|as|hai|ka|:|-|=))*\s*$",
                before,
                re.IGNORECASE,
            )
            if lm:
                spans.append((lm.start(), m.end()))
            return digits, spans
    return "", []


# --------------------------------------------------------------------------- fuzzy bike & part helpers
def fuzzy_find_bike_model(
    working_lower: str,
    bike_models: list[tuple[str, list[str]]],
    threshold: float = 85.0,
) -> Optional[tuple[str, int, int]]:
    """Fuzzy n-gram fallback for slightly misspelled ASR bike models (e.g. 'attiva 5g')."""
    tokens = list(re.finditer(r"[a-z0-9\-]+", working_lower))
    if not tokens:
        return None
    best: Optional[tuple[float, str, int, int]] = None
    # Pre-filter aliases >= 5 chars to prevent spurious matches on tiny tokens
    candidates = [
        (canonical, alias)
        for canonical, aliases in bike_models
        for alias in aliases
        if len(alias) >= 5
    ]
    for n in (3, 2, 1):
        for idx in range(len(tokens) - n + 1):
            span_tokens = tokens[idx : idx + n]
            phrase = " ".join(t.group(0) for t in span_tokens)
            if len(phrase) < 5 or phrase.isdigit():
                continue
            for canonical, alias in candidates:
                if abs(len(phrase) - len(alias)) > 3:
                    continue
                # First character similarity helps reject unrelated words
                if phrase[0] != alias[0] and fuzz.ratio(phrase, alias) < 90:
                    continue
                score = fuzz.ratio(phrase, alias)
                if score >= threshold and (best is None or score > best[0]):
                    best = (score, canonical, span_tokens[0].start(), span_tokens[-1].end())
    if best:
        return best[1], best[2], best[3]
    return None


def fuzzy_find_part_hits(
    working_lower: str,
    parts: list[dict],
    occupied_spans: list[tuple[int, int]],
    threshold: float = 86.0,
) -> list[tuple[int, int, str, str]]:
    """Return [(start, end, part_code, keyword)] for ASR-misspelled spare part phrases."""
    tokens = list(re.finditer(r"[a-z0-9]+", working_lower))
    if not tokens:
        return []
    kw_pool: list[tuple[str, str]] = []
    for part in parts:
        if part.get("category") == "labour":
            continue
        for kw in part.get("keywords", []) or []:
            kw_l = kw.strip().lower()
            if kw_l.isascii() and len(kw_l) >= 6:
                kw_pool.append((part["part_code"], kw_l))

    hits: list[tuple[float, int, int, str, str]] = []
    for n in (3, 2):
        for idx in range(len(tokens) - n + 1):
            span = tokens[idx : idx + n]
            s, e = span[0].start(), span[-1].end()
            if any(not (e <= os_ or s >= oe) for os_, oe in occupied_spans):
                continue
            phrase = " ".join(t.group(0) for t in span)
            if len(phrase) < 6:
                continue
            for code, kw in kw_pool:
                if abs(len(phrase) - len(kw)) > 3:
                    continue
                score = fuzz.ratio(phrase, kw)
                if score >= threshold:
                    hits.append((score, s, e, code, kw))

    hits.sort(key=lambda h: (-h[0], -(h[2] - h[1]), h[1]))
    chosen: list[tuple[int, int, str, str]] = []
    seen_codes: set[str] = set()
    for _score, s, e, code, kw in hits:
        if code in seen_codes:
            continue
        if any(not (e <= cs or s >= ce) for cs, ce, _, _ in chosen):
            continue
        seen_codes.add(code)
        chosen.append((s, e, code, kw))
    return chosen


# --------------------------------------------------------------------------- customer name slot extractor
_LABEL_PREFIX_RX = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:"
    r"customer(?:'s)?\s+(?:ka\s+)?naam|"
    r"customer(?:'s)?\s+name|"
    r"owner(?:'s)?\s+(?:ka\s+)?name|"
    r"client(?:'s)?\s+name|"
    r"rider(?:'s)?\s+name|"
    r"(?:my|his|her)\s+name|"
    r"naam|name|"
    r"(?:customer|owner)\b|"
    r"(?:mr|mrs|ms|shri|sri)\.?"
    r")"
    r"(?:\s+(?:is|as|hai|ko|ka|called|named|:|-|=))*\s+",
    re.IGNORECASE,
)

_LEADING_FILLER_RX = re.compile(
    r"^(?:is|as|hai|called|named|for|by|of|the|a|an|this|that|sir|madam|bro)\b[\s:.\-]*",
    re.IGNORECASE,
)

# Words that can NEVER be part of a customer's name
NAME_STOP_WORDS = {
    "customer", "owner", "client", "rider", "naam", "name", "as", "is", "hai", "called", "named",
    "mobile", "phone", "contact", "whatsapp", "cell", "mob", "ph", "number", "no", "num",
    "bike", "scooter", "scooty", "vehicle", "two", "wheeler", "model", "reg", "registration",
    "plate", "rc", "complaint", "complaints", "reported", "report", "notes", "note",
    "say", "said", "speaking", "telling", "tell", "give", "add", "create", "make", "book",
    "today", "tomorrow", "yesterday", "morning", "evening", "urgent", "immediately",
    "check", "checkup", "inspect", "inspection", "test", "ride", "getting", "having", "has", "have",
    "was", "were", "will", "would", "should", "can", "could", "there", "here", "this", "that",
    "his", "her", "my", "our", "your", "their", "he", "she", "it", "they", "we", "i",
    "and", "or", "but", "with", "without", "for", "from", "into", "onto", "near", "about",
    "please", "kindly", "thanks", "thank", "you", "ok", "okay", "yes", "yeah", "sir", "ji",
    "front", "rear", "back", "side", "left", "right", "top", "bottom", "both",
    "tight", "loose", "noise", "sound", "leak", "leaking", "broken", "worn", "jam", "jammed",
    "change", "changed", "replace", "replaced", "replacement", "repair", "fix", "service",
    "full", "general", "standard", "major", "minor", "complete", "wash", "washing", "dhulai",
    "issue", "issues", "problem", "problems", "fault", "damage", "damaged", "bad", "kharab",
    "not", "working", "starting", "pickup", "drop", "mileage", "heating", "vibration", "awaaz",
    "making", "doing", "giving", "showing", "coming", "going", "creating", "getting", "running",
    "stopping", "leaking", "smoking", "vibrating", "shaking", "slipping", "grinding", "clicking",
    "rattling", "knocking", "missing", "stalling", "pulling", "drifting", "wobbling", "burning",
    "sounding", "feeling", "looking", "becoming", "turning", "pressing", "jerking", "sticking",
    "checking", "inspecting", "replacing", "changing", "repairing", "fixing", "cleaning", "washing",
    "servicing", "tuning", "adjusting", "lubricating", "tightening", "loosening", "opening", "closing",
    "need", "needs", "needed", "want", "wants", "wanted", "require", "requires", "required",
    "very", "much", "lot", "some", "little", "heavy", "low", "high", "weak", "dead", "flat",
    "old", "new", "hard", "soft", "slow", "fast", "stuck", "loose", "noise", "noises", "smoke",
    "smell", "sound", "sounds", "power", "when", "while", "during", "after", "before", "sometimes",
    "always", "often", "still", "even", "only", "just", "also", "plus", "too", "both", "all",
    "oil", "brake", "brakes", "clutch", "chain", "sprocket", "tyre", "tire", "puncture",
    "horn", "indicator", "bulb", "disc", "pad", "shoe", "cable", "wire", "filter", "plug",
    "spark", "battery", "engine", "shock", "absorber", "suspension", "gear", "gearbox",
    "exhaust", "wheel", "handle", "handlebar", "mirror", "mirrors", "seat", "headlight", "taillight",
    "petrol", "fuel", "tank", "carburettor", "carburetor", "injector", "self", "kick", "stand",
    "meter", "speedometer", "fork", "forks", "rim", "tube", "tubeless", "air", "coolant",
    "throttle", "accelerator", "wiring", "fuse", "relay", "switch", "coil", "piston", "valve",
    "tappet", "gasket", "seal", "seals", "bearing", "bearings", "bush", "lever", "pedal", "mudguard",
    "visor", "panel", "body", "scratch", "dent", "rust", "lock", "key", "lube", "grease",
    "ki", "ka", "ke", "ko", "se", "me", "mein", "pe", "par", "wala", "wali", "wale", "badalna", "karo",
    "karna", "kardo", "karwa", "bhi", "aur", "nahi", "nhi", "ho", "raha", "rahi", "rahe",
    "gaya", "gayi", "gaye", "lag", "laga", "dekho", "dekhna", "chahiye", "dena", "lena",
    "bhai", "bhaiya", "anna",
}


def _clean_name_words(segment: str, extra_stop: set[str]) -> list[str]:
    """Extract 1-3 valid name words from the start of ``segment``."""
    seg = segment.lstrip(" \t,.;:-–=/")
    # Strip any repeated leading filler words like "as", "is", "called"
    for _ in range(3):
        stripped = _LEADING_FILLER_RX.sub("", seg, count=1)
        if stripped == seg:
            break
        seg = stripped.lstrip(" \t,.;:-–=/")

    words: list[str] = []
    for m in re.finditer(r"([^\s,.;:|/]+)|([,.;:|/])", seg):
        word, sep = m.group(1), m.group(2)
        if sep:
            if words:
                break
            continue
        clean = word.strip("'\"()[]{}")
        low = clean.lower()
        if not clean or any(ch.isdigit() for ch in clean):
            break
        if low in extra_stop or low in NAME_STOP_WORDS:
            break
        if not re.fullmatch(r"[^\W\d_]+(?:['’.\-][^\W\d_]+)*", clean):
            break
        words.append(clean)
        if len(words) == 3:
            break
    return words


def _format_name(words: list[str]) -> str:
    return " ".join(w.capitalize() if w.isascii() else w for w in words)


def extract_customer_name(
    residual_text: str,
    full_text: str,
    extra_stop: set[str],
) -> str:
    """Extract customer name from explicit labels first, then from clean masked residual."""
    # 1. Explicit label anywhere in residual (or full text if residual was over-masked)
    for source in (residual_text, full_text):
        for m in _LABEL_PREFIX_RX.finditer(source):
            tail = source[m.end() :]
            words = _clean_name_words(tail, extra_stop)
            if words:
                return _format_name(words)

    # 2. Clean residual chunks (after phone, reg, bike model & issues have been masked out)
    # Split on delimiters or excessive space gaps left by masked spans
    chunks = re.split(r"[,.;:|/\n]+|\s{3,}", residual_text)
    candidates: list[list[str]] = []
    for chunk in chunks:
        chunk = chunk.strip(" -–\t")
        if not chunk:
            continue
        # Walk words inside the chunk and take the first valid name run
        tokens = chunk.split()
        run: list[str] = []
        for tok in tokens:
            w = tok.strip("'\"()[]{}")
            low = w.lower()
            if not w or any(ch.isdigit() for ch in w) or low in extra_stop or low in NAME_STOP_WORDS:
                if run:
                    break
                continue
            if not re.fullmatch(r"[^\W\d_]+(?:['’.\-][^\W\d_]+)*", w):
                if run:
                    break
                continue
            run.append(w)
            if len(run) == 3:
                break
        if run:
            candidates.append(run)

    if candidates:
        # Prefer 1-2 word proper names (shortest clean non-empty candidate)
        candidates.sort(key=lambda r: (len(r) > 2, -len("".join(r))))
        return _format_name(candidates[0])

    return "Walk-in Customer"


# --------------------------------------------------------------------------- Optional LLM structured parser
class StructuredNLUOutput(BaseModel):
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    bike_model: Optional[str] = None
    registration_number: Optional[str] = None
    issues: list[str] = Field(default_factory=list)
    full_service: bool = False


def extract_with_llm(transcript: str) -> Optional[StructuredNLUOutput]:
    """Optional structured extraction using Gemini or OpenAI-compatible API if configured."""
    prompt = (
        "Extract two-wheeler service intake fields from the user transcript. "
        "Return ONLY valid JSON with keys: customer_name (string or null), "
        "customer_phone (10-digit Indian mobile string or null), "
        "bike_model (string or null), registration_number (string or null), "
        "issues (array of short repair/symptom phrases), full_service (boolean). "
        "Never include labels like 'customer name' or 'as' inside customer_name.\n\n"
        f"Transcript: {transcript}"
    )
    if config.GEMINI_API_KEY:
        try:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{config.GEMINI_MODEL}:generateContent?key={config.GEMINI_API_KEY}"
            )
            resp = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
                },
                timeout=4,
            )
            if resp.ok:
                data: Any = resp.json()
                raw = data["candidates"][0]["content"]["parts"][0]["text"]
                return StructuredNLUOutput.model_validate(json.loads(raw))
        except Exception as exc:
            log.debug("Gemini NLU fallback to local model: %s", exc)

    if config.OPENAI_API_KEY:
        try:
            resp = requests.post(
                f"{config.OPENAI_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
                json={
                    "model": config.OPENAI_MODEL,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=4,
            )
            if resp.ok:
                raw = resp.json()["choices"][0]["message"]["content"]
                return StructuredNLUOutput.model_validate(json.loads(raw))
        except Exception as exc:
            log.debug("OpenAI NLU fallback to local model: %s", exc)

    return None
