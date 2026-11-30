"""Order-independent multilingual NLU voice-note parser for GarageBol.

Uses a multi-stage Span-Masking Slot-Extraction & Fuzzy Entity Model
(``backend.nlu_model``) with optional LLM structured-extraction augmentation
when ``GEMINI_API_KEY`` or ``OPENAI_API_KEY`` is configured.
Understands English, Hinglish and the Hindi / Telugu / Tamil keywords stored in
the ``spare_parts`` collection regardless of clause or field ordering.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, Optional

from backend.nlu_model import (
    NAME_STOP_WORDS,
    extract_customer_name,
    extract_phone_slot,
    extract_with_llm,
    fuzzy_find_bike_model,
    fuzzy_find_part_hits,
    mask_span,
    normalize_spoken_digits,
)

# --------------------------------------------------------------------------- registration numbers
STATE_CODES = (
    "AP|TS|KA|TN|MH|DL|GJ|RJ|UP|MP|KL|WB|HR|PB|BR|OD|OR|CG|JH|UK|UA|HP|GA|AS|"
    "AN|CH|DN|DD|JK|LA|LD|ML|MN|MZ|NL|PY|SK|TR|AR"
)
REG_RE = re.compile(
    rf"(?<![A-Za-z0-9])({STATE_CODES})[\s\-]*(\d{{1,2}})[\s\-]*([A-Za-z]{{1,3}})[\s\-]*(\d{{4}})(?![A-Za-z0-9])",
    re.IGNORECASE,
)
BH_REG_RE = re.compile(
    r"(?<![A-Za-z0-9])(\d{2})[\s\-]*(BH)[\s\-]*(\d{4})[\s\-]*([A-Za-z]{1,2})(?![A-Za-z0-9])",
    re.IGNORECASE,
)
PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?0?([6-9](?:[\s\-]*\d){9})(?!\d)")


def normalize_reg(text: str | None) -> str:
    """Return a registration number in canonical form ``AP05 CX 4412`` (best effort)."""
    if not text:
        return ""
    m = REG_RE.search(text)
    if m:
        rto = m.group(2).zfill(2)
        return f"{m.group(1).upper()}{rto} {m.group(3).upper()} {m.group(4)}"
    bh = BH_REG_RE.search(text)
    if bh:
        return f"{bh.group(1)} BH {bh.group(3)} {bh.group(4).upper()}"
    return re.sub(r"\s+", " ", text.strip().upper())


# --------------------------------------------------------------------------- bike models
# (canonical name, [aliases]) - aliases are lower-case; spaces/hyphens are optional when matching.
BIKE_MODELS: list[tuple[str, list[str]]] = [
    ("Activa 3G", ["activa 3g"]),
    ("Activa 4G", ["activa 4g"]),
    ("Activa 5G", ["activa 5g"]),
    ("Activa 6G", ["activa 6g"]),
    ("Activa 125", ["activa 125"]),
    ("Activa", ["activa"]),
    ("Splendor Plus", ["splendor plus", "splendor+"]),
    ("Super Splendor", ["super splendor"]),
    ("Splendor", ["splendor"]),
    ("HF Deluxe", ["hf deluxe", "hf dlx"]),
    ("Passion Pro", ["passion pro"]),
    ("Glamour", ["glamour"]),
    ("Pulsar N160", ["pulsar n160", "pulsar n 160"]),
    ("Pulsar RS200", ["pulsar rs200", "pulsar rs 200", "rs200"]),
    ("Pulsar NS200", ["pulsar ns200", "pulsar ns 200", "ns200", "ns 200"]),
    ("Pulsar 125", ["pulsar 125"]),
    ("Pulsar 150", ["pulsar 150"]),
    ("Pulsar 180", ["pulsar 180"]),
    ("Pulsar 220", ["pulsar 220"]),
    ("Pulsar", ["pulsar"]),
    ("Platina 110", ["platina 110"]),
    ("Platina", ["platina"]),
    ("CT100", ["ct100", "ct 100"]),
    ("Avenger", ["avenger"]),
    ("Apache RTR 160", ["apache rtr 160", "apache 160", "rtr 160"]),
    ("Apache RTR 200", ["apache rtr 200", "apache 200", "rtr 200"]),
    ("Apache", ["apache"]),
    ("Jupiter 125", ["jupiter 125"]),
    ("Jupiter", ["jupiter"]),
    ("Ntorq", ["ntorq", "n torq"]),
    ("iQube", ["iqube", "i qube"]),
    ("XL100", ["xl100", "xl 100"]),
    ("Access 125", ["access 125", "suzuki access"]),
    ("Avenis", ["avenis"]),
    ("Burgman Street", ["burgman street"]),
    ("Burgman", ["burgman"]),
    ("Gixxer", ["gixxer"]),
    ("Shine", ["shine"]),
    ("SP 125", ["sp 125", "sp125"]),
    ("Unicorn", ["unicorn"]),
    ("Dio", ["dio"]),
    ("Hornet", ["hornet"]),
    ("Livo", ["livo"]),
    ("Dream Yuga", ["dream yuga"]),
    ("Classic 350", ["classic 350", "classic"]),
    ("Bullet 350", ["bullet 350", "bullet"]),
    ("Meteor 350", ["meteor 350", "meteor"]),
    ("Hunter 350", ["hunter 350", "hunter"]),
    ("Himalayan", ["himalayan"]),
    ("FZ", ["fz", "fz-s", "fzs"]),
    ("R15", ["r15", "r 15"]),
    ("MT-15", ["mt-15", "mt 15", "mt15"]),
    ("RayZR", ["rayzr", "ray zr"]),
    ("Fascino", ["fascino"]),
    ("Pleasure Plus", ["pleasure plus", "pleasure+"]),
    ("Destini 125", ["destini 125", "destini"]),
    ("Maestro Edge", ["maestro edge", "maestro"]),
    ("Xtreme 160R", ["xtreme 160r", "xtreme 160"]),
    ("Raider 125", ["raider 125", "raider"]),
    ("Ronin", ["ronin"]),
    ("Scooty Pep", ["scooty pep", "scooty"]),
    ("Vespa", ["vespa"]),
    ("Duke 390", ["duke 390"]),
    ("Duke 250", ["duke 250"]),
    ("Duke 200", ["duke 200", "duke"]),
    ("Zest", ["zest"]),
    ("Ola S1", ["ola s1", "ola s 1"]),
    ("Ather 450X", ["ather 450x", "ather 450", "ather"]),
    ("Chetak", ["chetak"]),
]


def _alias_regex(alias: str) -> re.Pattern[str]:
    tokens = [t for t in re.split(r"[\s\-]+", alias.strip()) if t]
    body = r"[\s\-]*".join(re.escape(t) for t in tokens)
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])")


_MODEL_PATTERNS: list[tuple[int, re.Pattern[str], str]] = sorted(
    (
        (len(alias), _alias_regex(alias), canonical)
        for canonical, aliases in BIKE_MODELS
        for alias in aliases
    ),
    key=lambda t: -t[0],
)


def find_bike_model(text_lower: str) -> Optional[tuple[str, int, int]]:
    """Return (canonical model, start, end) of the longest alias found, else fuzzy fallback."""
    for _length, pattern, canonical in _MODEL_PATTERNS:
        m = pattern.search(text_lower)
        if m:
            return canonical, m.start(), m.end()
    return fuzzy_find_bike_model(text_lower, BIKE_MODELS)


# --------------------------------------------------------------------------- diagnostic (amber) issues
# keyword -> (label, component, severity, suggested diagnostic action)
DIAGNOSTIC_RULES: dict[str, tuple[str, str, str, str]] = {
    "unusual noise": ("Unusual noise", "Engine / Drivetrain", "High",
                      "Test-ride and locate the noise source: chain, tappet, bearings, exhaust or clutch."),
    "engine noise": ("Engine noise", "Engine", "High",
                     "Check oil level, tappet clearance, cam chain tension and listen for bearing noise."),
    "engine sound": ("Engine sound", "Engine", "High",
                     "Check oil level, tappet clearance, cam chain tension and listen for bearing noise."),
    "awaaz": ("Noise (awaaz)", "Unspecified", "Medium",
              "Identify where the sound comes from with a short test ride before quoting."),
    "आवाज़": ("Noise (awaaz)", "Unspecified", "Medium",
              "Identify where the sound comes from with a short test ride before quoting."),
    "आवाज": ("Noise (awaaz)", "Unspecified", "Medium",
             "Identify where the sound comes from with a short test ride before quoting."),
    "shock absorber leak": ("Shock absorber leak", "Suspension", "High",
                            "Inspect fork / shock oil seals; replace seals or the shock absorber unit."),
    "shock leak": ("Shock absorber leak", "Suspension", "High",
                   "Inspect fork / shock oil seals; replace seals or the shock absorber unit."),
    "oil leak": ("Oil leak", "Engine", "Medium",
                 "Locate the leak: drain bolt, gasket, oil seal or filter housing."),
    "vibration": ("Vibration", "Chassis / Engine mounts", "Medium",
                  "Check wheel balance, engine mounts, chain and handlebar bolts."),
    "clutch tight": ("Clutch tight", "Clutch", "Medium",
                     "Lubricate or adjust the clutch cable and check lever free play."),
    "clutch is tight": ("Clutch tight", "Clutch", "Medium",
                        "Lubricate or adjust the clutch cable and check lever free play."),
    "front brake loose": ("Front brake loose", "Front brake", "High",
                          "Safety item: check pads, caliper / drum, cable or fluid and adjust free play."),
    "brake loose": ("Brake loose", "Brakes", "High",
                    "Safety item: check pads / shoes, cable or fluid and adjust free play."),
    "starting problem": ("Starting problem", "Starting system", "Medium",
                         "Check battery, spark plug, self-start motor and fuel supply."),
    "pickup drop": ("Pickup drop", "Engine / Fuel system", "Medium",
                    "Check air filter, spark plug, carburettor / injector and clutch plate."),
    "mileage issue": ("Mileage issue", "Fuel system", "Low",
                      "Check air filter, carburettor tuning, tyre pressure and spark plug."),
    "heating": ("Engine heating", "Engine cooling", "High",
                "Check oil level and quality, cooling-fin airflow and ignition timing."),
}

# component hints used to enrich generic diagnostics ("engine making unusual noise")
_COMPONENT_HINTS = [
    ("engine", "Engine"), ("chain", "Chain / Sprocket"), ("brake", "Brakes"),
    ("clutch", "Clutch"), ("suspension", "Suspension"), ("exhaust", "Exhaust"),
    ("wheel", "Wheel"), ("handle", "Handlebar"), ("gear", "Gearbox"),
]

# --------------------------------------------------------------------------- generic helpers
_ACTION_RE = re.compile(
    r"(?:\s+(?:is|are|was|has|have|got|getting))?"
    r"(?:\s+(?:not\s+working|worn\s*out|worn|jammed|jam|broken|damaged|change|changed|replacement|"
    r"replace|replaced|leaking|leak|loose|tight|problem|issue|noise|puncture|bad|kharab|repair|"
    r"check|badalna|needed|required)){1,3}"
)

_REG_LABEL_RX = re.compile(
    r"(?:(?:reg(?:istration)?|vehicle|bike|plate)\s*(?:no|num|number)?(?:\s*(?:is|as|hai|:|-|=))*\s*)$",
    re.IGNORECASE,
)
_MODEL_LABEL_RX = re.compile(
    r"(?:(?:bike|scooter|scooty|two\s*wheeler|vehicle)\s*(?:model|name)?(?:\s*(?:is|as|hai|:|-|=))*\s*)$",
    re.IGNORECASE,
)


@lru_cache(maxsize=4096)
def _kw_regex(keyword: str) -> Optional[re.Pattern[str]]:
    kw = keyword.strip().lower()
    if not kw:
        return None
    body = r"\s+".join(re.escape(p) for p in kw.split())
    if kw.isascii():
        return re.compile(rf"(?<![a-z0-9]){body}(?:s|es)?(?![a-z0-9])")
    return re.compile(body)


@dataclass
class Hit:
    start: int
    end: int
    kind: str          # "part" | "diag"
    key: str           # part_code or diagnostic keyword
    keyword: str
    phrase: str = ""   # human readable phrase from the transcript


@dataclass
class ParseResult:
    transcript: str
    registration_number: str = ""
    bike_model: str = ""
    customer_name: str = "Walk-in Customer"
    customer_phone: str = ""
    part_hits: list[Hit] = field(default_factory=list)
    diag_hits: list[Hit] = field(default_factory=list)
    full_service: bool = False
    labour_code: str = "STD_LABOUR"
    reported_issues: list[str] = field(default_factory=list)
    parser_engine: str = "nlu-slot-model-v2"


def _tokens(texts: Iterable[str]) -> set[str]:
    out: set[str] = set()
    for t in texts:
        for w in re.findall(r"[^\W\d_]+", t.lower()):
            out.add(w)
    return out


def _collect_hits(norm: str, parts: list[dict]) -> tuple[list[Hit], list[Hit], bool]:
    candidates: list[Hit] = []
    for part in parts:
        for kw in part.get("keywords", []) or []:
            rx = _kw_regex(kw)
            if not rx:
                continue
            for m in rx.finditer(norm):
                candidates.append(Hit(m.start(), m.end(), "part", part["part_code"], kw))
    for kw in DIAGNOSTIC_RULES:
        rx = _kw_regex(kw)
        if not rx:
            continue
        for m in rx.finditer(norm):
            candidates.append(Hit(m.start(), m.end(), "diag", kw, kw))

    # longest match wins, no overlaps
    candidates.sort(key=lambda h: (-(h.end - h.start), h.start))
    accepted: list[Hit] = []
    for cand in candidates:
        if all(cand.end <= a.start or cand.start >= a.end for a in accepted):
            accepted.append(cand)

    # Fuzzy fallback for ASR typos on unmasked parts (e.g., "cluch cable", "enjin oil")
    occupied = [(h.start, h.end) for h in accepted]
    already_codes = {h.key for h in accepted if h.kind == "part"}
    for s, e, code, kw in fuzzy_find_part_hits(norm, parts, occupied):
        if code not in already_codes:
            accepted.append(Hit(s, e, "part", code, kw))
            already_codes.add(code)

    accepted.sort(key=lambda h: h.start)

    part_hits: list[Hit] = []
    diag_hits: list[Hit] = []
    seen_parts: set[str] = set()
    seen_diag: set[str] = set()
    full_service = False
    parts_by_code = {p["part_code"]: p for p in parts}
    for hit in accepted:
        if hit.kind == "part":
            part = parts_by_code[hit.key]
            if part.get("category") == "labour":
                if hit.key == "FULL_SERVICE":
                    full_service = True
                continue  # labour is added once by the pricing engine
            if hit.key in seen_parts:
                continue
            seen_parts.add(hit.key)
            part_hits.append(hit)
        else:
            label = DIAGNOSTIC_RULES[hit.key][0]
            if label in seen_diag:
                continue
            seen_diag.add(label)
            diag_hits.append(hit)
    return part_hits, diag_hits, full_service


def _phrase_end(norm: str, hit: Hit) -> int:
    end = hit.end
    m = _ACTION_RE.match(norm, end)
    if m:
        end = m.end()
    return end


def _phrase(original: str, norm: str, hit: Hit) -> str:
    """Readable issue phrase: matched keyword plus trailing action words ('worn', 'jam', ...)."""
    end = _phrase_end(norm, hit)
    text = original[hit.start:end] if len(original) == len(norm) else norm[hit.start:end]
    text = re.sub(r"\s+", " ", text).strip(" ,.;")
    return text[:1].upper() + text[1:] if text else hit.keyword


def parse_transcript(transcript: str, parts: list[dict]) -> ParseResult:
    """Parse a voice / typed transcript against the spare-part catalogue (order-independent)."""
    raw = re.sub(r"\s+", " ", transcript or "").strip()
    text = normalize_spoken_digits(raw)
    result = ParseResult(transcript=raw)

    # Working copy with span-masking (preserves character offsets for accurate slicing)
    working = text

    # 1. Phone number (any grouping, anywhere in text) -> mask label + digits
    phone, phone_spans = extract_phone_slot(working)
    if phone:
        result.customer_phone = phone
        for s, e in phone_spans:
            working = mask_span(working, s, e)

    # 2. Registration number (anywhere in text) -> mask optional label + plate
    reg_m = REG_RE.search(working)
    bh_m = None if reg_m else BH_REG_RE.search(working)
    plate_match = reg_m or bh_m
    if plate_match:
        if reg_m:
            rto = reg_m.group(2).zfill(2)
            result.registration_number = (
                f"{reg_m.group(1).upper()}{rto} {reg_m.group(3).upper()} {reg_m.group(4)}"
            )
        else:
            result.registration_number = (
                f"{bh_m.group(1)} BH {bh_m.group(3)} {bh_m.group(4).upper()}"  # type: ignore[union-attr]
            )
        s = plate_match.start()
        lm = _REG_LABEL_RX.search(working[:s])
        if lm:
            s = lm.start()
        working = mask_span(working, s, plate_match.end())

    # 3. Bike model (exact longest or fuzzy) -> mask optional label + model
    model = find_bike_model(working.lower())
    if model:
        result.bike_model = model[0]
        s, e = model[1], model[2]
        lm = _MODEL_LABEL_RX.search(working[:s])
        if lm:
            s = lm.start()
        working = mask_span(working, s, e)

    # 4. Issues (parts + diagnostics) on unmasked working copy so phone/reg/model tokens never collide
    norm_working = working.lower()
    part_hits, diag_hits, full_service = _collect_hits(norm_working, parts)
    for hit in part_hits + diag_hits:
        hit.phrase = _phrase(working, norm_working, hit)
    result.part_hits, result.diag_hits = part_hits, diag_hits
    result.full_service = full_service
    result.labour_code = "FULL_SERVICE" if full_service else "STD_LABOUR"
    if full_service:
        result.reported_issues.append("Full service")
    result.reported_issues += [h.phrase for h in sorted(part_hits + diag_hits, key=lambda h: h.start)]

    # Mask matched parts, diagnostics, and full-service triggers from working copy before extracting name
    residual = working
    for hit in part_hits + diag_hits:
        residual = mask_span(residual, hit.start, _phrase_end(norm_working, hit))
    for part in parts:
        if part.get("category") == "labour":
            for kw in part.get("keywords", []) or []:
                rx = _kw_regex(kw)
                if rx:
                    for m in rx.finditer(residual.lower()):
                        residual = mask_span(residual, m.start(), m.end())

    # 5. Customer name (label-aware + clean masked residual)
    extra_stop = set(NAME_STOP_WORDS)
    extra_stop |= _tokens(kw for p in parts for kw in (p.get("keywords") or []))
    extra_stop |= _tokens(DIAGNOSTIC_RULES.keys())
    extra_stop |= _tokens(alias for _c, aliases in BIKE_MODELS for alias in aliases)
    result.customer_name = extract_customer_name(residual, working, extra_stop)

    # 6. Optional LLM structured NLU augmentation when GEMINI_API_KEY / OPENAI_API_KEY is configured
    llm_out = extract_with_llm(raw)
    if llm_out is not None:
        result.parser_engine = "nlu-slot-model-v2+llm"
        if llm_out.customer_name and result.customer_name == "Walk-in Customer":
            cleaned = llm_out.customer_name.strip()
            if cleaned and cleaned.lower() not in extra_stop:
                result.customer_name = cleaned
        if llm_out.customer_phone and not result.customer_phone:
            digits = re.sub(r"\D", "", llm_out.customer_phone)[-10:]
            if len(digits) == 10 and digits[0] in "6789":
                result.customer_phone = digits
        if llm_out.registration_number and not result.registration_number:
            result.registration_number = normalize_reg(llm_out.registration_number)
        if llm_out.bike_model and not result.bike_model:
            matched = find_bike_model(llm_out.bike_model.lower())
            result.bike_model = matched[0] if matched else llm_out.bike_model.strip()

    return result


def diagnostic_context(norm_text: str, hit: Hit) -> str:
    """Component name for a diagnostic hit, using up to 25 characters of context before it."""
    label, component, _sev, _act = DIAGNOSTIC_RULES[hit.key]
    if component in ("Engine / Drivetrain", "Unspecified"):
        window = norm_text[max(0, hit.start - 25): hit.start]
        for needle, comp in _COMPONENT_HINTS:
            if needle in window:
                return comp
    return component
