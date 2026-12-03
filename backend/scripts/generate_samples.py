"""Generates the demo scenarios: realistic vendor submissions + their PDF documents.
Run:  python scripts/generate_samples.py   (from backend/)
"""
import json, random, io
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib import colors

ROOT = Path(__file__).resolve().parents[1] / "samples"
W, H = A4


def _header(c, title, subtitle, color=colors.HexColor("#1f3a5f")):
    c.setFillColor(color); c.rect(0, H - 90, W, 90, fill=1, stroke=0)
    c.setFillColor(colors.white); c.setFont("Helvetica-Bold", 17); c.drawString(40, H - 50, title)
    c.setFont("Helvetica", 10); c.drawString(40, H - 70, subtitle)
    c.setFillColor(colors.black)


def _rows(c, rows, y=H - 140, label_w=210):
    for label, value in rows:
        c.setFont("Helvetica-Bold", 10.5); c.drawString(40, y, f"{label}:")
        c.setFont("Helvetica", 10.5)
        for i, line in enumerate(str(value).split("\n")):
            c.drawString(40 + label_w, y - i * 14, line)
        y -= 22 + 14 * (str(value).count("\n"))
    return y


def _footer(c, text):
    c.setFont("Helvetica-Oblique", 8); c.setFillColor(colors.grey)
    c.drawString(40, 40, text); c.setFillColor(colors.black)


def incorporation_in(path, name, cin, date, office, llp=False):
    c = canvas.Canvas(str(path), pagesize=A4)
    _header(c, "CERTIFICATE OF INCORPORATION", "Government of India · Ministry of Corporate Affairs · Registrar of Companies")
    y = _rows(c, [
        ("Name of the " + ("LLP" if llp else "Company"), name),
        ("LLP Identification Number" if llp else "Corporate Identity Number (CIN)", cin),
        ("Date of Incorporation", date),
        ("Registered Office", office),
        ("Type", "Limited Liability Partnership" if llp else "Company limited by shares (Private)"),
    ])
    c.setFont("Helvetica", 10)
    c.drawString(40, y - 20, "I hereby certify that the above is incorporated under the Companies Act, 2013.")
    c.drawString(40, y - 60, "Digitally signed by: Registrar of Companies")
    _footer(c, "Mailing address of Registrar: MCA, Shastri Bhawan, New Delhi. Sample document generated for a demo.")
    c.save()


def incorporation_gb(path, name, number, date, office):
    c = canvas.Canvas(str(path), pagesize=A4)
    _header(c, "CERTIFICATE OF INCORPORATION OF A PRIVATE LIMITED COMPANY", "Companies House · England and Wales", colors.HexColor("#2b2b2b"))
    y = _rows(c, [("Company Name", name), ("Company Number", number), ("Date of Incorporation", date), ("Registered Office", office)])
    c.setFont("Helvetica", 10); c.drawString(40, y - 20, "The Registrar of Companies for England and Wales hereby certifies that the company is limited by shares.")
    _footer(c, "Sample document generated for a demo.")
    c.save()


def gst_cert(path, gstin, legal, trade, constitution, address, state):
    c = canvas.Canvas(str(path), pagesize=A4)
    _header(c, "Form GST REG-06  ·  Registration Certificate", "Government of India · Goods and Services Tax", colors.HexColor("#0b5d3b"))
    _rows(c, [
        ("Registration Number (GSTIN)", gstin), ("Legal Name", legal), ("Trade Name, if any", trade),
        ("Constitution of Business", constitution), ("Address of Principal Place of Business", address),
        ("State", state), ("Date of Liability", "01/07/2017"), ("Type of Registration", "Regular"),
    ], label_w=250)
    _footer(c, "This is a system generated digitally signed Registration Certificate. Sample document for a demo.")
    c.save()


def vat_cert_gb(path, vat, name, address):
    c = canvas.Canvas(str(path), pagesize=A4)
    _header(c, "Certificate of Registration for VAT", "HM Revenue & Customs", colors.HexColor("#28455a"))
    _rows(c, [("VAT Registration Number", vat), ("Name", name), ("Principal place of business", address), ("Effective date of registration", "14 March 2021")])
    _footer(c, "Sample document generated for a demo.")
    c.save()


def bank_letter(path, bank, holder, acct, code_label, code, branch):
    c = canvas.Canvas(str(path), pagesize=A4)
    _header(c, f"{bank}", "Account Confirmation Letter", colors.HexColor("#003a70"))
    y = _rows(c, [("Account Holder Name", holder), ("Account Number", acct), (code_label, code), ("Branch", branch), ("Account Type", "Current Account"), ("Account Status", "Active")])
    c.setFont("Helvetica", 10); c.drawString(40, y - 20, "This is to confirm that the above account is maintained with us. Issued at the request of the customer.")
    c.drawString(40, y - 60, "Authorised Signatory, Branch Manager")
    _footer(c, "Sample document generated for a demo.")
    c.save()


def cancelled_cheque(path, bank, holder, acct, ifsc, branch):
    c = canvas.Canvas(str(path), pagesize=(W, 300))
    c.setFillColor(colors.HexColor("#e8f1f8")); c.rect(20, 20, W - 40, 260, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#003a70")); c.setFont("Helvetica-Bold", 15); c.drawString(40, 250, bank)
    c.setFont("Helvetica", 9); c.setFillColor(colors.black); c.drawString(40, 236, f"Branch: {branch}")
    c.drawString(40, 222, f"IFSC: {ifsc}")
    c.drawString(40, 180, "Pay ______________________________________________________   or Bearer")
    c.drawString(40, 150, "Rupees ____________________________________________   Rs. ________")
    c.drawString(40, 110, f"A/c No. {acct}")
    c.setFont("Helvetica-Bold", 10); c.drawString(W - 260, 80, f"Account Holder Name: {holder}")
    c.setStrokeColor(colors.red); c.setLineWidth(3); c.line(60, 60, W - 60, 230); c.line(60, 230, W - 60, 60)
    c.setFillColor(colors.red); c.setFont("Helvetica-Bold", 28); c.drawString(W / 2 - 80, 140, "CANCELLED")
    c.setFillColor(colors.black); c.setFont("Courier", 11); c.drawString(120, 35, f"000123  110240021  {acct[-6:]}  29")
    c.save()


def invoice(path, seller, buyer, number):
    c = canvas.Canvas(str(path), pagesize=A4)
    _header(c, "TAX INVOICE", seller, colors.HexColor("#5b2a86"))
    y = _rows(c, [("Invoice No", number), ("Invoice Date", "03 Nov 2026"), ("Bill To", buyer), ("Description", "Data analytics retainer — October 2026"), ("Amount", "GBP 8,400.00"), ("VAT 20%", "GBP 1,680.00"), ("Total Due", "GBP 10,080.00")])
    c.setFont("Helvetica", 10); c.drawString(40, y - 20, "Payment terms: 30 days. Please quote the invoice number with payment.")
    _footer(c, "Sample document generated for a demo.")
    c.save()


def make_scanned(src: Path, dst: Path, seed=7):
    """Turn a clean PDF into an image-only 'scanned' PDF (no text layer): rotate, noise, blur."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter
    random.seed(seed)
    pdf = pdfium.PdfDocument(str(src))
    img = pdf[0].render(scale=150 / 72).to_pil().convert("L")
    img = img.rotate(0.9, expand=True, fillcolor=245)
    px = img.load()
    for _ in range(img.size[0] * img.size[1] // 60):
        x, y = random.randrange(img.size[0]), random.randrange(img.size[1])
        px[x, y] = random.choice([120, 160, 200])
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    img.save(dst, "PDF", resolution=150)
    src.unlink()


SCENARIOS = [
    {
        "id": "happy-nimbus",
        "title": "Clean Indian vendor",
        "kind": "happy",
        "expect": "approved",
        "blurb": "All fields line up with the documents. The form says 'Pvt. Ltd.' and the documents say 'Private Limited'; name normalisation should treat these as the same.",
        "form": {
            "legal_name": "Nimbus Logistics Pvt. Ltd.", "entity_type": "private_limited", "country": "IN",
            "address": "42, 2nd Cross, Indiranagar", "city": "Bengaluru", "state": "Karnataka", "postal_code": "560038",
            "tax_id": "29AAHCN4821K1Z4", "pan": "AAHCN4821K",
            "contact_name": "Ananya Rao", "contact_email": "ananya.rao@nimbuslogistics.in", "contact_phone": "+91 98450 11223",
            "category": "Freight & logistics", "annual_spend_inr": 2400000,
            "bank_account_holder": "Nimbus Logistics Private Limited", "bank_account_number": "50200012345678", "bank_code": "HDFC0001234",
        },
    },
    {
        "id": "edge-bank-name",
        "title": "Bank account in a person's name",
        "kind": "edge",
        "expect": "pending",
        "blurb": "Everything looks fine on the form, but the cancelled cheque is for the director's personal account, not the company's. Paying a third party is a classic payment-fraud and compliance risk.",
        "fix": {"file": "kaveri_company_bank_letter.pdf", "hint": "To demo the resubmission: open the run, click Edit & resubmit, swap in this bank letter and change the account number to 001505008877."},
        "form": {
            "legal_name": "Kaveri Agro Foods Private Limited", "entity_type": "private_limited", "country": "IN",
            "address": "B-14, Okhla Industrial Area Phase II", "city": "New Delhi", "state": "Delhi", "postal_code": "110020",
            "tax_id": "07AAKCK7310M1Z8", "pan": "AAKCK7310M",
            "contact_name": "Ramesh Kumar", "contact_email": "ramesh@kaveriagro.com", "contact_phone": "+91 98110 44567",
            "category": "Food ingredients", "annual_spend_inr": 1800000,
            "bank_account_holder": "Kaveri Agro Foods Pvt Ltd", "bank_account_number": "001501564421", "bank_code": "ICIC0000015",
        },
    },
    {
        "id": "edge-scanned-state",
        "title": "Scanned GST cert, wrong state",
        "kind": "edge",
        "expect": "pending",
        "blurb": "The GST certificate is a scanned image, so it has to go through OCR or vision. The GSTIN passes its checksum, but its state code (27, Maharashtra) doesn't match the Delhi address. You only catch this by cross-referencing fields.",
        "form": {
            "legal_name": "Vertex Components LLP", "entity_type": "llp", "country": "IN",
            "address": "Plot 7, Udyog Vihar, Naraina", "city": "New Delhi", "state": "Delhi", "postal_code": "110028",
            "tax_id": "27AAJFV5562P1ZA", "pan": "AAJFV5562P",
            "contact_name": "Meera Iyer", "contact_email": "accounts@vertexcomponents.co.in", "contact_phone": "+91 99100 77881",
            "category": "Electronic components", "annual_spend_inr": 3600000,
            "bank_account_holder": "Vertex Components LLP", "bank_account_number": "3920011104472", "bank_code": "SBIN0001708",
        },
    },
    {
        "id": "edge-duplicate-bank",
        "title": "Look-alike vendor reusing a bank account",
        "kind": "edge",
        "expect": "rejected",
        "blurb": "A new 'Orien Supply Co' submits a valid GSTIN, but its bank account already belongs to the active vendor 'Orion Supplies'. This is a known impersonation pattern, so it's rejected and sent to compliance. The vendor isn't told why.",
        "form": {
            "legal_name": "Orien Supply Co Private Limited", "entity_type": "private_limited", "country": "IN",
            "address": "18, Anna Salai, Teynampet", "city": "Chennai", "state": "Tamil Nadu", "postal_code": "600018",
            "tax_id": "33AACCO9117R1ZY", "pan": "AACCO9117R",
            "contact_name": "S. Prakash", "contact_email": "orien.supply@gmail.com", "contact_phone": "+91 90030 22119",
            "category": "Office supplies", "annual_spend_inr": 4200000,
            "bank_account_holder": "Orien Supply Co Private Limited", "bank_account_number": "912010045671234", "bank_code": "UTIB0000441",
        },
    },
    {
        "id": "edge-uk-wrong-docs",
        "title": "UK vendor: wrong-country tax ID and wrong document",
        "kind": "edge",
        "expect": "pending",
        "blurb": "A UK company enters an Indian GSTIN in the tax ID field (a copy-paste slip) and uploads an invoice where the bank letter should be. The process has to check rules by country and recognise document types, then ask for exactly the right fixes.",
        "form": {
            "legal_name": "Thames Analytics Ltd", "entity_type": "private_limited", "country": "GB",
            "address": "71 Clerkenwell Road", "city": "London", "state": "England", "postal_code": "EC1R 5BL",
            "tax_id": "07AAFCV5562P1ZM", "pan": "",
            "contact_name": "Oliver Hart", "contact_email": "finance@thamesanalytics.co.uk", "contact_phone": "+44 20 7946 0321",
            "category": "Analytics services", "annual_spend_inr": 9000000,
            "bank_account_holder": "Thames Analytics Ltd", "bank_account_number": "GB33BUKB20201555555555", "bank_code": "BUKBGB22",
        },
    },
]

DOCS = {
    "happy-nimbus": {
        "incorporation_certificate": lambda p: incorporation_in(p, "NIMBUS LOGISTICS PRIVATE LIMITED", "U63090KA2019PTC124587", "14/06/2019", "42, 2nd Cross, Indiranagar, Bengaluru, Karnataka 560038"),
        "tax_certificate": lambda p: gst_cert(p, "29AAHCN4821K1Z4", "NIMBUS LOGISTICS PRIVATE LIMITED", "NIMBUS LOGISTICS", "Private Limited Company", "42, 2nd Cross, Indiranagar,\nBengaluru 560038", "Karnataka"),
        "bank_proof": lambda p: bank_letter(p, "HDFC Bank Ltd", "NIMBUS LOGISTICS PVT LTD", "50200012345678", "IFSC", "HDFC0001234", "Indiranagar, Bengaluru"),
    },
    "edge-bank-name": {
        "incorporation_certificate": lambda p: incorporation_in(p, "KAVERI AGRO FOODS PRIVATE LIMITED", "U15400DL2020PTC367120", "02/09/2020", "B-14, Okhla Industrial Area Phase II, New Delhi 110020"),
        "tax_certificate": lambda p: gst_cert(p, "07AAKCK7310M1Z8", "KAVERI AGRO FOODS PRIVATE LIMITED", "KAVERI FOODS", "Private Limited Company", "B-14, Okhla Industrial Area Phase II,\nNew Delhi 110020", "Delhi"),
        "bank_proof": lambda p: cancelled_cheque(p, "ICICI Bank", "RAMESH KUMAR", "001501564421", "ICIC0000015", "Okhla, New Delhi"),
    },
    "edge-scanned-state": {
        "incorporation_certificate": lambda p: incorporation_in(p, "VERTEX COMPONENTS LLP", "AAK-5562", "21/01/2018", "Plot 7, Udyog Vihar, Naraina, New Delhi 110028", llp=True),
        "tax_certificate": "SCANNED",
        "bank_proof": lambda p: bank_letter(p, "State Bank of India", "VERTEX COMPONENTS LLP", "3920011104472", "IFSC", "SBIN0001708", "Naraina, New Delhi"),
    },
    "edge-duplicate-bank": {
        "incorporation_certificate": lambda p: incorporation_in(p, "ORIEN SUPPLY CO PRIVATE LIMITED", "U52100TN2026PTC171009", "08/08/2026", "18, Anna Salai, Teynampet, Chennai 600018"),
        "tax_certificate": lambda p: gst_cert(p, "33AACCO9117R1ZY", "ORIEN SUPPLY CO PRIVATE LIMITED", "ORIEN SUPPLY", "Private Limited Company", "18, Anna Salai, Teynampet,\nChennai 600018", "Tamil Nadu"),
        "bank_proof": lambda p: bank_letter(p, "Axis Bank Ltd", "ORIEN SUPPLY CO PVT LTD", "912010045671234", "IFSC", "UTIB0000441", "Teynampet, Chennai"),
    },
    "edge-uk-wrong-docs": {
        "incorporation_certificate": lambda p: incorporation_gb(p, "THAMES ANALYTICS LTD", "13579246", "9 February 2021", "71 Clerkenwell Road, London EC1R 5BL"),
        "tax_certificate": lambda p: vat_cert_gb(p, "GB 318 4462 07", "THAMES ANALYTICS LTD", "71 Clerkenwell Road, London EC1R 5BL"),
        "bank_proof": lambda p: invoice(p, "Thames Analytics Ltd · 71 Clerkenwell Road, London", "Acme Retail India Pvt Ltd", "TA-2026-0117"),
    },
}

FILENAMES = {
    "incorporation_certificate": "certificate_of_incorporation.pdf",
    "tax_certificate": "tax_registration_certificate.pdf",
    "bank_proof": "bank_proof.pdf",
}


def main():
    ROOT.mkdir(exist_ok=True)
    for sc in SCENARIOS:
        d = ROOT / sc["id"]; d.mkdir(exist_ok=True)
        sc["documents"] = {}
        for slot, fn in DOCS[sc["id"]].items():
            path = d / FILENAMES[slot]
            if fn == "SCANNED":
                path = d / "gst_certificate_scan.pdf"
                tmp = d / "_clean.pdf"
                gst_cert(tmp, "27AAJFV5562P1ZA", "VERTEX COMPONENTS LLP", "VERTEX COMPONENTS", "Limited Liability Partnership",
                         "Unit 12, MIDC Bhosari,\nPune 411026", "Maharashtra")
                make_scanned(tmp, path)
            else:
                fn(path)
            sc["documents"][slot] = path.name
    (ROOT / "fixes").mkdir(exist_ok=True)
    bank_letter(ROOT / "fixes" / "kaveri_company_bank_letter.pdf", "ICICI Bank Ltd", "KAVERI AGRO FOODS PRIVATE LIMITED",
                "001505008877", "IFSC", "ICIC0000015", "Okhla, New Delhi")
    (ROOT / "scenarios.json").write_text(json.dumps(SCENARIOS, indent=2, ensure_ascii=False))
    print("generated", len(SCENARIOS), "scenarios into", ROOT)


if __name__ == "__main__":
    main()
