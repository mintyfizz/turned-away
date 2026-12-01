"""Transform helpers: turn RASFF's free-text lab results into numbers.

Real examples this has to cope with (all from RASFF Window):
    "0.073"            plain number
    "0,15"             decimal comma
    "17.6+/-5.3"       measurement uncertainty
    "14,3 +/- 2,9"     both at once
    "0,6; 0,363; 0,5"  several samples in one field
    "<0.01" / ">1000"  censored values
    "positiv", "detected", "nicht nachweisbar"  qualitative, any language
    limit "8 µg" with unit "/kg"                unit split across two fields
Anything not understood is reported as `unparsed`, never guessed.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- values

DETECTED = {
    "detected", "positive", "positiv", "positif", "positivo", "present", "presence",
    "presente", "présence", "aanwezig", "nachgewiesen", "nachweisbar", "rilevato",
    "detectado", "detecté", "détecté", "found", "yes", "wykryto", "prisutno", "pozitivno",
}
ABSENT = {
    "not detected", "no detected", "absent", "absence", "abscence", "no presence",
    "negative", "negativ", "négatif", "nicht nachweisbar", "nicht nachgewiesen",
    "non rilevato", "niet aangetoond", "nie wykryto", "not detectable", "nd", "n.d.",
    "0 in 25g", "absence in 25g", "absence/25g",
}
# limits written as a rule rather than a number
NOT_PERMITTED = ("not allowed", "not authorised", "not authorized", "not permitted",
                 "undeclared", "zero tolerance", "prohibited", "unauthorised")

_NUM = r"\d+(?:[.,]\d+)*"
_SCI = r"\d+(?:[.,]\d+)?[eE][+-]?\d+"
_UNCERT = re.compile(rf"^\s*({_NUM})\s*(?:\+/-|±|\+-)\s*({_NUM})")
_CENSORED = re.compile(rf"^\s*(<=|>=|<|>|≤|≥)\s*({_NUM})")
_ENUMERATED = re.compile(r"^\s*(?:\d+\)|[a-z]\))")  # "1) 1.5e+03cfu/g , 2) ..."
# "1,100" could be 1100 or 1.1; "0,035" cannot be a thousands group
_THOUSANDS_AMBIGUOUS = re.compile(r"^[1-9]\d{0,2},\d{3}$")


def to_float(token: str) -> tuple[float, list[str]]:
    """Parse one number written with '.' or ',' as decimal separator."""
    flags: list[str] = []
    t = token.strip()
    if "," in t and "." in t:
        # the separator that comes last is the decimal one: 1.234,5 or 1,234.5
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        if _THOUSANDS_AMBIGUOUS.match(t):
            flags.append("ambiguous_separator")  # "1,100" -> read as 1.1 (EU convention)
        t = t.replace(",", ".")
    if re.search(r"[eE]", t):
        return float(t), flags
    if t.count(".") > 1:  # 1.234.567 style thousands
        head, _, tail = t.rpartition(".")
        t = head.replace(".", "") + "." + tail
    return float(t), flags


def _norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).strip().lower()
    return re.sub(r"\s+", " ", s).strip(" .\"'”“")


@dataclass
class ParsedValue:
    status: str                      # numeric | qualitative | unparsed | empty
    values: list[float] = field(default_factory=list)
    value_max: float | None = None   # worst sample, used for comparisons
    uncertainty: float | None = None
    censor: str | None = None        # '<' or '>' when the lab reported a bound
    qualitative: str | None = None   # detected | absent
    flags: list[str] = field(default_factory=list)


def parse_value(raw: str | None) -> ParsedValue:
    if raw is None or not str(raw).strip():
        return ParsedValue(status="empty")
    text = _norm_text(str(raw))

    if text in ABSENT or text.startswith(("not detected", "absence", "abscence", "no presence")):
        return ParsedValue(status="qualitative", qualitative="absent")
    if text in DETECTED or re.match(r"^(detected|positive|presence|present)\b", text):
        flags = []
        m = re.search(r"in (\d+|one|two|three|four|five) out of (\d+|five|ten)", text)
        if m:
            flags.append("units_positive_reported")  # "presence/25gr in 2 out of 5 units"
        return ParsedValue(status="qualitative", qualitative="detected", flags=flags)
    if any(p in text for p in NOT_PERMITTED):
        return ParsedValue(status="qualitative", qualitative="not_permitted")

    if _ENUMERATED.match(text) or re.search(_SCI, text):
        # numbered sample lists and scientific notation: take every number, report the worst
        body = re.sub(r"(?:^|[,;\s])(?:\d+|[a-z])\)", " ", text)
        nums = re.findall(rf"{_SCI}|{_NUM}", body)
        if nums:
            vals = [to_float(n.replace(",", ".") if "e" in n.lower() else n)[0] for n in nums]
            return ParsedValue("numeric", vals, max(vals),
                               flags=["multiple_samples"] if len(vals) > 1 else [])

    # strip a trailing unit written inside the value ("8 µg", "0.5 mg/kg")
    text = re.sub(r"\s*(mg|µg|ug|μg|ng|g)(\s*/\s*k?g)?$", "", text)

    m = _UNCERT.match(text)
    if m:
        v, f1 = to_float(m.group(1))
        u, f2 = to_float(m.group(2))
        return ParsedValue("numeric", [v], v, u, flags=f1 + f2)

    m = _CENSORED.match(text)
    if m:
        v, f = to_float(m.group(2))
        sign = ">" if m.group(1) in (">", ">=", "≥") else "<"
        return ParsedValue("numeric", [v], v, censor=sign, flags=f)

    # several samples: "0,6; 0,363; 0,5" or "2.1 / 3.4"
    parts = [p for p in re.split(r"\s*[;|/]\s*|\s+-\s+|\s+and\s+|\s+en\s+|\s+et\s+", text) if p]
    if parts and all(re.fullmatch(_NUM, p) for p in parts):
        vals, flags = [], []
        for p in parts:
            v, f = to_float(p)
            vals.append(v)
            flags += f
        if len(vals) > 1:
            flags.append("multiple_samples")
        return ParsedValue("numeric", vals, max(vals), flags=sorted(set(flags)))

    return ParsedValue(status="unparsed", flags=["unrecognised_text"])


# --------------------------------------------------------------------------- units

# factor converts the unit to mg/kg (= ppm) for concentration units
_MASS_PER_KG = {
    "g/kg": 1000.0, "mg/kg": 1.0, "ppm": 1.0, "µg/kg": 0.001, "ppb": 0.001,
    "ng/kg": 1e-6, "ppt": 1e-6, "mg/g": 1000.0, "µg/g": 1.0, "ng/g": 0.001,
    "%": 10000.0, "g/100g": 10000.0, "mg/100g": 10.0, "µg/100g": 0.01,
}
_VOLUME = {"mg/l": 1.0, "µg/l": 0.001, "ng/l": 1e-6, "g/l": 1000.0, "mg/dm²": None, "mg/dm2": None}
_MICRO = ("cfu", "mpn", "/25g", "/25 g", "/10g", "/g", "in 25g", "pfu", "copies")


@dataclass
class ParsedUnit:
    unit: str | None          # cleaned unit label
    family: str               # mass_per_kg | volume | microbiological | other | none
    to_mg_per_kg: float | None


def parse_unit(raw: str | None, value_text: str | None = None) -> ParsedUnit:
    """Normalise a unit. `value_text` lets us rebuild units split across fields
    ("8 µg" + "/kg")."""
    if (raw is None or not raw.strip()) and not value_text:
        return ParsedUnit(None, "none", None)
    u = _norm_text(raw or "")
    u = u.replace("μ", "µ").replace("ug", "µg").replace("mcg", "µg").replace(" ", "")
    u = u.split("-")[0] if " - " in (raw or "") else u  # "mg/kg - ppm" -> "mg/kg"
    u = u.replace("mg/kg-ppm", "mg/kg").replace("µg/kg-ppb", "µg/kg")

    if u.startswith("/") and value_text:
        m = re.search(r"(mg|µg|ug|μg|ng|g)\s*$", value_text.strip().replace("μ", "µ"))
        if m:
            u = m.group(1).replace("ug", "µg") + u

    if u in _MASS_PER_KG:  # before the micro check: "µg/g" must not match "/g"
        return ParsedUnit(u, "mass_per_kg", _MASS_PER_KG[u])
    if any(k in u for k in _MICRO):
        return ParsedUnit(u, "microbiological", None)
    if u in _VOLUME:
        return ParsedUnit(u, "volume", _VOLUME[u])
    if not u:
        return ParsedUnit(None, "none", None)
    return ParsedUnit(u, "other", None)
