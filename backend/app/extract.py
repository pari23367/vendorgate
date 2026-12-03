"""Document reading: text layer -> OCR fallback -> field extraction (Gemini if configured, rules otherwise)."""
import io, os, re, shutil, time
import pdfplumber
from . import llm

DOC_TYPES = ["incorporation_certificate", "tax_certificate", "bank_proof", "invoice", "other"]
DOC_LABELS = {
    "incorporation_certificate": "Certificate of incorporation",
    "tax_certificate": "Tax registration certificate",
    "bank_proof": "Bank proof (letter / cancelled cheque)",
    "invoice": "Invoice",
    "other": "Unrecognised document",
}

KEYWORDS = {
    "tax_certificate": ["gst reg-06", "gstin", "goods and services tax", "vat registration", "registration for vat", "hm revenue", "irs", "employer identification"],
    "incorporation_certificate": ["certificate of incorporation", "corporate identity number", "companies house", "registrar of companies", "llp identification", "company number"],
    "bank_proof": ["cancelled", "account holder", "account confirmation", "a/c no", "ifsc", "account number", "sort code"],
    "invoice": ["invoice", "bill to", "total due", "payment terms", "invoice no"],
}

LABELS = {
    "legal_name": ["name of the company", "name of the llp", "company name", "legal name", "name"],
    "tax_id": ["registration number (gstin)", "gstin", "vat registration number", "employer identification number", "ein"],
    "registration_number": ["corporate identity number (cin)", "corporate identity number", "llp identification number", "company number", "cin"],
    "incorporation_date": ["date of incorporation"],
    "account_holder": ["account holder name", "account holder", "account name"],
    "account_number": ["account number", "a/c no", "iban"],
    "bank_code": ["ifsc", "sort code", "swift", "bic"],
    "state": ["state"],
    "address": ["address of principal place of business", "principal place of business", "registered office"],
}


def _tesseract():
    """pytesseract, pointed at a standard Windows install when tesseract is not on PATH."""
    import pytesseract
    if not shutil.which("tesseract"):
        for c in ("C:/Program Files/Tesseract-OCR/tesseract.exe",
                  "C:/Program Files (x86)/Tesseract-OCR/tesseract.exe",
                  os.path.expandvars("$LOCALAPPDATA/Tesseract-OCR/tesseract.exe")):
            if os.path.isfile(c):
                pytesseract.pytesseract.tesseract_cmd = c
                break
    return pytesseract


# ------------------------------------------------------------------ text
def _ocr_pdf(data: bytes):
    import pypdfium2 as pdfium
    pytesseract = _tesseract()
    pdf = pdfium.PdfDocument(data)
    texts, first_png = [], None
    for i in range(min(len(pdf), 3)):
        img = pdf[i].render(scale=200 / 72).to_pil()
        if first_png is None:
            buf = io.BytesIO(); img.save(buf, "PNG"); first_png = buf.getvalue()
        texts.append(pytesseract.image_to_string(img, config="--psm 6"))
    return "\n".join(texts), first_png


def _page_png(data: bytes):
    import pypdfium2 as pdfium
    img = pdfium.PdfDocument(data)[0].render(scale=150 / 72).to_pil()
    buf = io.BytesIO(); img.save(buf, "PNG"); return buf.getvalue()


def get_text(data: bytes, filename: str):
    """Returns (text, method, page_png). method: text_layer | ocr | image_ocr."""
    name = filename.lower()
    if name.endswith((".png", ".jpg", ".jpeg", ".webp")):
        from PIL import Image
        pytesseract = _tesseract()
        img = Image.open(io.BytesIO(data))
        buf = io.BytesIO(); img.convert("RGB").save(buf, "PNG")
        return pytesseract.image_to_string(img, config="--psm 6"), "image_ocr", buf.getvalue()
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages[:3])
    if len(text.strip()) >= 40:
        return text, "text_layer", None
    text, png = _ocr_pdf(data)
    return text, "ocr", png


# ------------------------------------------------------------------ rules
def classify(text: str):
    t = text.lower()
    scores = {k: sum(1 for kw in kws if kw in t) for k, kws in KEYWORDS.items()}
    # an invoice may mention account numbers; bank docs rarely say "invoice"
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return "other", 0.0, scores
    total = sum(scores.values())
    return best, round(scores[best] / total, 2), scores


def _clean(v: str) -> str:
    return re.sub(r"\s+", " ", v).strip(" :.-")


def rule_extract(text: str) -> dict:
    out = {}
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for line in lines:
        if ":" not in line:
            continue
        label, _, value = line.partition(":")
        label_l = label.strip().lower()
        value = _clean(value)
        if not value:
            continue
        # longest matching synonym wins ("account holder name" beats "name")
        best = None
        for field, syns in LABELS.items():
            for s in syns:
                if label_l == s or label_l.endswith(s):
                    if best is None or len(s) > len(best[1]):
                        best = (field, s)
        if best and best[0] not in out:
            out[best[0]] = value
    # pattern fallbacks (work even when labels are mangled by OCR)
    up = text.upper()
    if "tax_id" not in out:
        m = re.search(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", up) or re.search(r"\bGB ?\d{3} ?\d{4} ?\d{2}\b", up)
        if m: out["tax_id"] = m.group(0)
    if "bank_code" not in out:
        m = re.search(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", up)
        if m: out["bank_code"] = m.group(0)
    if "account_number" not in out:
        m = re.search(r"A/C NO\.?\s*([0-9]{9,18})", up)
        if m: out["account_number"] = m.group(1)
    # bank name = first non-empty line of a bank doc
    if lines:
        out.setdefault("issuer", lines[0][:80])
    return out


# ------------------------------------------------------------------ gemini
GEMINI_PROMPT = """You are reading a vendor onboarding document for an accounts-payable team.
Return ONLY a JSON object with these keys (use null when absent; copy values exactly as printed):
{
 "document_type": one of ["incorporation_certificate","tax_certificate","bank_proof","invoice","other"],
 "legal_name": entity name as printed,
 "tax_id": GSTIN / VAT / EIN if printed,
 "registration_number": CIN / LLPIN / company number,
 "incorporation_date": as printed,
 "account_holder": bank account holder name,
 "account_number": bank account number or IBAN,
 "bank_code": IFSC / sort code / SWIFT,
 "issuer": issuing bank or authority,
 "state": state/region of the address,
 "address": principal address,
 "confidence": 0-1 how legible and unambiguous the document is
}
Bank proof includes cancelled cheques and bank confirmation letters. An invoice is NOT bank proof."""


def read_document(data: bytes, filename: str) -> dict:
    t0 = time.time()
    res = {"filename": filename, "log": []}
    try:
        text, method, png = get_text(data, filename)
    except Exception as e:
        return {**res, "readable": False, "error": f"could not open file: {e}", "method": "failed", "fields": {}, "doc_type": "other", "ms": 0}
    res["text_method"] = method
    res["log"].append({"text_layer": "Read embedded PDF text", "ocr": "No text layer: scanned document, ran OCR", "image_ocr": "Image upload, ran OCR"}[method])
    res["chars"] = len(text.strip())
    res["text_preview"] = text.strip()[:600]

    rule_type, conf, scores = classify(text)
    rule_fields = rule_extract(text)
    res["doc_type"], res["fields"], res["confidence"], res["extractor"] = rule_type, rule_fields, conf, "rules"

    if llm.enabled():
        try:
            if png is None and method == "text_layer" and len(text.strip()) < 200:
                png = _page_png(data)
            prompt = GEMINI_PROMPT + ("" if png else f"\n\nDOCUMENT TEXT:\n{text[:6000]}")
            g, model, ms = llm.gemini_json(prompt, image_png=png)
            fields = {k: _clean(str(v)) for k, v in g.items() if v not in (None, "", "null") and k not in ("document_type", "confidence")}
            gtype = g.get("document_type") if g.get("document_type") in DOC_TYPES else rule_type
            res.update(doc_type=gtype, fields=fields, confidence=float(g.get("confidence") or 0.8),
                       extractor=f"gemini ({model}{', vision' if png else ''})")
            res["log"].append(f"Gemini extracted {len(fields)} fields in {ms} ms")
            if gtype != rule_type:
                res["log"].append(f"Note: keyword classifier said '{rule_type}', Gemini said '{gtype}'. Using Gemini's call.")
        except Exception as e:
            res["log"].append(f"Gemini unavailable ({str(e)[:80]}). Fell back to rule-based extraction")
    else:
        res["log"].append("Rule-based extraction (no Gemini key configured)")

    res["readable"] = res["chars"] >= 40 and bool(res["fields"])
    res["ms"] = int((time.time() - t0) * 1000)
    return res
