"""Pure, deterministic validators. No I/O, no LLM. Everything here is unit-testable."""
import re
from rapidfuzz import fuzz

ALNUM = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# GST state codes (subset; enough for the demo, easy to extend)
GST_STATE_CODES = {
    "01": "Jammu and Kashmir", "03": "Punjab", "06": "Haryana", "07": "Delhi",
    "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "19": "West Bengal",
    "23": "Madhya Pradesh", "24": "Gujarat", "27": "Maharashtra", "29": "Karnataka",
    "32": "Kerala", "33": "Tamil Nadu", "36": "Telangana", "37": "Andhra Pradesh",
}

# 4th character of PAN -> holder type
PAN_HOLDER_TYPE = {
    "C": "company", "P": "individual", "F": "firm_llp", "H": "huf",
    "A": "aop", "T": "trust", "B": "boi", "G": "government", "L": "local_authority",
}
ENTITY_TO_PAN_CHAR = {
    "private_limited": "C", "public_limited": "C", "llp": "F",
    "partnership": "F", "proprietorship": "P",
}

# IFSC bank prefixes (subset)
IFSC_BANKS = {
    "HDFC": "HDFC Bank", "ICIC": "ICICI Bank", "SBIN": "State Bank of India",
    "UTIB": "Axis Bank", "KKBK": "Kotak Mahindra Bank", "PUNB": "Punjab National Bank",
    "YESB": "Yes Bank", "IDFB": "IDFC First Bank",
}

FREE_EMAIL_DOMAINS = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "rediffmail.com", "proton.me", "icloud.com"}

IBAN_LENGTHS = {"GB": 22, "DE": 22, "FR": 27, "NL": 18, "IE": 22, "ES": 24, "IT": 27, "AE": 23}


# ---------------------------------------------------------------- tax IDs
def gstin_checksum(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        prod = ALNUM.index(ch) * (1 if i % 2 == 0 else 2)
        total += prod // 36 + prod % 36
    return ALNUM[(36 - total % 36) % 36]


GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
EIN_RE = re.compile(r"^\d{2}-?\d{7}$")
GB_VAT_RE = re.compile(r"^GB(\d{9}|\d{12})$")


def validate_gstin(g: str) -> dict:
    g = (g or "").strip().upper()
    if not GSTIN_RE.match(g):
        return {"ok": False, "reason": "does not match the 15-character GSTIN pattern"}
    if g[:2] not in GST_STATE_CODES:
        return {"ok": False, "reason": f"unknown state code {g[:2]}"}
    expected = gstin_checksum(g[:14])
    if expected != g[14]:
        return {"ok": False, "reason": f"checksum digit is '{g[14]}', expected '{expected}' (likely a typo)"}
    return {"ok": True, "state_code": g[:2], "state": GST_STATE_CODES[g[:2]], "pan": g[2:12]}


def validate_pan(p: str) -> dict:
    p = (p or "").strip().upper()
    if not PAN_RE.match(p):
        return {"ok": False, "reason": "does not match PAN pattern AAAAA9999A"}
    return {"ok": True, "holder_type": PAN_HOLDER_TYPE.get(p[3], "unknown"), "holder_char": p[3]}


def validate_ifsc(code: str) -> dict:
    code = (code or "").strip().upper()
    if not IFSC_RE.match(code):
        return {"ok": False, "reason": "IFSC must be 4 letters, a 0, then 6 characters"}
    return {"ok": True, "bank": IFSC_BANKS.get(code[:4], f"bank code {code[:4]}")}


def validate_iban(iban: str) -> dict:
    s = re.sub(r"\s+", "", (iban or "")).upper()
    if not re.match(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$", s):
        return {"ok": False, "reason": "not an IBAN shape"}
    cc = s[:2]
    if cc in IBAN_LENGTHS and len(s) != IBAN_LENGTHS[cc]:
        return {"ok": False, "reason": f"{cc} IBANs are {IBAN_LENGTHS[cc]} characters, got {len(s)}"}
    rearranged = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in rearranged)
    if int(num) % 97 != 1:
        return {"ok": False, "reason": "IBAN check digits fail mod-97 (likely a typo)"}
    return {"ok": True, "country": cc}


def detect_tax_id_type(t: str) -> str:
    t = (t or "").strip().upper().replace(" ", "")
    if GSTIN_RE.match(t):
        return "IN_GSTIN"
    if GB_VAT_RE.match(t):
        return "GB_VAT"
    if EIN_RE.match(t):
        return "US_EIN"
    return "unknown"


EXPECTED_TAX_ID = {"IN": "IN_GSTIN", "GB": "GB_VAT", "US": "US_EIN"}
TAX_ID_LABEL = {"IN_GSTIN": "Indian GSTIN", "GB_VAT": "UK VAT number", "US_EIN": "US EIN", "unknown": "unrecognised format"}


def validate_email(e: str) -> dict:
    e = (e or "").strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", e):
        return {"ok": False, "reason": "invalid email address"}
    domain = e.split("@", 1)[1]
    return {"ok": True, "domain": domain, "free": domain in FREE_EMAIL_DOMAINS}


# ---------------------------------------------------------------- names
_SUFFIX_MAP = [
    (r"\bpvt\b", "private"), (r"\bprivate\b", "private"), (r"\bltd\b", "limited"),
    (r"\bco\b", "company"), (r"\bcorp\b", "corporation"), (r"\binc\b", "incorporated"),
    (r"&", " and "), (r"\bm/s\b", ""),
]
_LEGAL_SUFFIXES = {"private", "limited", "llp", "company", "incorporated", "corporation", "and", "the", "plc", "llc"}


def normalize_name(name: str) -> str:
    s = (name or "").lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9/ ]", " ", s)
    for pat, rep in _SUFFIX_MAP:
        s = re.sub(pat, rep, s)
    return re.sub(r"\s+", " ", s).strip()


def core_name(name: str) -> str:
    """Name with legal suffixes stripped — 'Nimbus Logistics Pvt Ltd' -> 'nimbus logistics'."""
    return " ".join(w for w in normalize_name(name).split() if w not in _LEGAL_SUFFIXES)


def name_similarity(a: str, b: str) -> int:
    if not a or not b:
        return 0
    full = fuzz.token_sort_ratio(normalize_name(a), normalize_name(b))
    core = fuzz.token_sort_ratio(core_name(a), core_name(b))
    return int(round(max(full, core)))


def name_verdict(score: int) -> str:
    if score >= 92:
        return "match"
    if score >= 80:
        return "near"
    return "mismatch"


def mask_account(acct: str) -> str:
    a = re.sub(r"\s+", "", acct or "")
    return ("•" * max(0, len(a) - 4)) + a[-4:] if a else ""


def norm_account(acct: str) -> str:
    return re.sub(r"[\s-]", "", (acct or "")).upper()
