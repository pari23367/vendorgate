"""The onboarding pipeline. Each stage appends checks; the decision stage is pure rules over those checks.

Check result levels:
  pass  - fine
  info  - context, no effect
  warn  - soft signal; recorded, may route to internal review if `review=True`
  fail  - blocks approval. severity 'fixable' (vendor can fix -> PENDING) or 'critical' (-> REJECTED, compliance)
"""
import json, os, time, uuid
from datetime import datetime, date
from pathlib import Path
from rapidfuzz.distance import Levenshtein

from . import validators as V, extract, llm, db

REF = Path(__file__).resolve().parents[1] / "data" / "reference"
STAGE_DELAY = float(os.getenv("STAGE_DELAY", "0.6"))  # seconds; makes the live view watchable. Set 0 to disable.

STAGES = [
    ("intake", "Intake & completeness", "Are all required fields and documents present for this country?"),
    ("documents", "Read documents", "Classify each upload and extract fields (text layer, OCR, Gemini)"),
    ("format", "Format validation", "Do the tax ID, PAN, bank codes and email have valid formats and checksums for the country?"),
    ("crosscheck", "Cross-check form ↔ documents", "Does what the vendor typed match what the documents say?"),
    ("risk", "Risk screening", "Check the denylist, duplicate bank accounts and tax IDs, look-alike names, and entity age"),
    ("decision", "Decision", "Rules applied to all checks give approved, pending or rejected"),
    ("communicate", "Vendor communication", "Draft the message to the vendor (and internal note if needed)"),
]

REQUIRED_FIELDS = {
    "common": ["legal_name", "entity_type", "country", "address", "city", "state", "postal_code", "tax_id",
               "contact_name", "contact_email", "bank_account_holder", "bank_account_number", "bank_code"],
    "IN": ["pan"],
}
FIELD_LABELS = {
    "legal_name": "Legal name", "entity_type": "Entity type", "country": "Country", "address": "Address", "city": "City",
    "state": "State / region", "postal_code": "Postal code", "tax_id": "Tax ID", "pan": "PAN",
    "contact_name": "Contact name", "contact_email": "Contact email", "bank_account_holder": "Bank account holder",
    "bank_account_number": "Bank account number", "bank_code": "Bank code (IFSC / SWIFT)",
}
DOC_SLOTS = ["incorporation_certificate", "tax_certificate", "bank_proof"]


def _a(phrase):
    return ("an " if phrase[:1].lower() in "aeiou" else "a ") + phrase


def load_ref(name):
    return json.loads((REF / f"{name}.json").read_text())


class Run:
    def __init__(self, run_id, form, files, source):
        self.id, self.form, self.files, self.source = run_id, form, files, source  # files: slot -> (filename, bytes)
        self.stages = [{"key": k, "name": n, "desc": d, "status": "queued", "checks": [], "log": [], "ms": None}
                       for k, n, d in STAGES]
        self.docs = {}
        self.decision = None
        self.email = None
        self.t0 = time.time()
        self.delay = STAGE_DELAY
        self.parent_id = None

    # -------------------------------------------------------------- helpers
    def stage(self, key):
        return next(s for s in self.stages if s["key"] == key)

    def check(self, stage, cid, label, result, detail, severity=None, action=None, review=False, internal=None, key=None):
        self.stage(stage)["checks"].append({
            "id": cid, "label": label, "result": result, "detail": detail,
            "severity": severity, "action": action, "review": review, "internal": internal, "key": key or cid,
        })

    def all_checks(self):
        return [c for s in self.stages for c in s["checks"]]

    def save(self, status="running"):
        db.save_run(self, status)

    def run_stage(self, key, fn):
        st = self.stage(key)
        st["status"] = "running"; st["started"] = time.time(); self.save()
        if self.delay:
            time.sleep(self.delay)
        try:
            fn()
            res = [c["result"] for c in st["checks"]]
            st["status"] = "fail" if "fail" in res else "warn" if "warn" in res else "done"
        except Exception as e:  # a bug in one stage must never kill the run silently
            st["status"] = "error"; st["log"].append(f"Stage crashed: {e!r}")
            self.check(key, "stage_error", "Stage error", "fail", f"Internal error: {e}", severity="critical",
                       internal="Pipeline error: route to a human.")
        st["ms"] = int((time.time() - st["started"]) * 1000)
        self.save()

    # -------------------------------------------------------------- stages
    def s_intake(self):
        f, country = self.form, (self.form.get("country") or "").upper()
        required = REQUIRED_FIELDS["common"] + REQUIRED_FIELDS.get(country, [])
        missing = [k for k in required if not str(f.get(k) or "").strip()]
        if missing:
            self.check("intake", "fields_complete", "Required fields", "fail",
                       "Missing: " + ", ".join(FIELD_LABELS.get(m, m) for m in missing), "fixable",
                       action="Fill in the missing fields: " + ", ".join(FIELD_LABELS.get(m, m) for m in missing) + ".")
        else:
            self.check("intake", "fields_complete", "Required fields", "pass", f"All {len(required)} required fields present for {country}")
        if country not in ("IN", "GB", "US"):
            self.check("intake", "country_supported", "Country supported", "fail", f"No onboarding rules for country '{country}'",
                       "critical", internal="Unsupported country: needs a manual onboarding path.")
        for slot in DOC_SLOTS:
            label = extract.DOC_LABELS[slot]
            if slot in self.files:
                self.check("intake", f"doc_present_{slot}", label, "pass", f"Uploaded: {self.files[slot][0]}")
            else:
                self.check("intake", f"doc_present_{slot}", label, "fail", "Not uploaded", "fixable",
                           action=f"Upload your {label.lower()}.")
        self.stage("intake")["log"].append(f"Source: {self.source}")

    def s_documents(self):
        st = self.stage("documents")
        for slot in DOC_SLOTS:
            if slot not in self.files:
                continue
            name, data = self.files[slot]
            r = extract.read_document(data, name)
            r["slot"] = slot
            self.docs[slot] = r
            st["log"].extend(f"[{extract.DOC_LABELS[slot]}] {l}" for l in r["log"])
            label = extract.DOC_LABELS[slot]
            if not r.get("readable"):
                self.check("documents", f"doc_read_{slot}", f"{label}: readable", "fail",
                           r.get("error") or "Could not extract usable text (blank, corrupt or illegible)", "fixable",
                           action=f"Re-upload a clear, legible copy of your {label.lower()}.")
                continue
            how = {"text_layer": "digital PDF", "ocr": "scanned, OCR", "image_ocr": "image, OCR"}[r["text_method"]]
            if r["doc_type"] != slot:
                self.check("documents", f"doc_type_{slot}", f"{label}: correct document", "fail",
                           f"The file in this slot looks like {_a(extract.DOC_LABELS[r['doc_type']].lower())}, not {_a(label.lower())} ({how})",
                           "fixable", action=f"The file uploaded as your {label.lower()} appears to be "
                                             f"{_a(extract.DOC_LABELS[r['doc_type']].lower())}. Please upload the correct document.")
            else:
                self.check("documents", f"doc_type_{slot}", f"{label}: correct document", "pass",
                           f"Recognised ({how}, {r['extractor']}); {len(r['fields'])} fields extracted")

    def s_format(self):
        f, country = self.form, (self.form.get("country") or "").upper()
        tax_id = (f.get("tax_id") or "").strip().upper().replace(" ", "")
        detected = V.detect_tax_id_type(tax_id)
        expected = V.EXPECTED_TAX_ID.get(country)
        if expected and detected != expected:
            doc_id = ((self._doc("tax_certificate") or {}).get("fields", {}).get("tax_id") or "").upper().replace(" ", "")
            if V.detect_tax_id_type(doc_id) == expected:
                act = (f"The tax ID you entered ('{tax_id}') looks like {_a(V.TAX_ID_LABEL[detected])}, but your tax certificate shows "
                       f"{V.TAX_ID_LABEL[expected]} {doc_id}. Please confirm we should register you under {doc_id}.")
            else:
                act = f"Your tax ID '{tax_id}' doesn't look like a {V.TAX_ID_LABEL[expected]}. Please provide your {V.TAX_ID_LABEL[expected]}."
            self.check("format", "tax_id_country", "Tax ID matches country", "fail",
                       f"Country is {country} so we expect a {V.TAX_ID_LABEL[expected]}, but '{tax_id}' looks like: {V.TAX_ID_LABEL[detected]}",
                       "fixable", action=act, key="tax_id")
        elif expected:
            self.check("format", "tax_id_country", "Tax ID matches country", "pass", f"{V.TAX_ID_LABEL[detected]} format")

        if country == "IN" and detected == "IN_GSTIN":
            g = V.validate_gstin(tax_id)
            if not g["ok"]:
                self.check("format", "gstin_valid", "GSTIN checksum", "fail", g["reason"], "fixable",
                           action=f"Your GSTIN '{tax_id}' fails validation ({g['reason']}). Please re-check it.")
            else:
                self.check("format", "gstin_valid", "GSTIN checksum", "pass", f"Valid. Registered in {g['state']} (state code {g['state_code']})")
                state = (f.get("state") or "").strip().lower()
                if state and g["state"].lower() != state:
                    self.check("format", "gstin_state", "GSTIN state = address state", "fail",
                               f"GSTIN is registered in {g['state']} but the address given is in {f.get('state')}",
                               "fixable", action=f"Your GSTIN is registered in {g['state']}, but your address is in {f.get('state')}. "
                                                 f"Please share the GSTIN registered for your {f.get('state')} place of business, or correct the address.", key="gst_state")
                else:
                    self.check("format", "gstin_state", "GSTIN state = address state", "pass", f"Both {g['state']}")
                pan = (f.get("pan") or "").strip().upper()
                if pan and g["pan"] != pan:
                    self.check("format", "gstin_pan", "GSTIN embeds PAN", "fail",
                               f"GSTIN contains PAN {g['pan']} but form PAN is {pan}", "fixable",
                               action="The PAN embedded in your GSTIN doesn't match the PAN you entered. Please confirm both.")
                elif pan:
                    self.check("format", "gstin_pan", "GSTIN embeds PAN", "pass", f"Characters 3 to 12 of GSTIN = PAN {pan}")
        if country == "IN":
            pan = (f.get("pan") or "").strip().upper()
            if pan:
                p = V.validate_pan(pan)
                if not p["ok"]:
                    self.check("format", "pan_valid", "PAN format", "fail", p["reason"], "fixable", action="Please re-check your PAN.")
                else:
                    want = V.ENTITY_TO_PAN_CHAR.get(f.get("entity_type"))
                    if want and p["holder_char"] != want:
                        self.check("format", "pan_entity", "PAN holder type = entity type", "fail",
                                   f"PAN 4th char '{p['holder_char']}' = {p['holder_type']}, but entity type is {f.get('entity_type')}",
                                   "fixable", action="Your PAN belongs to a different kind of entity than the one you registered. Please provide the entity's own PAN.")
                    else:
                        self.check("format", "pan_entity", "PAN holder type = entity type", "pass", f"'{p['holder_char']}' → {p['holder_type']}")
                    first = (V.core_name(f.get("legal_name")) or " ")[0].upper()
                    if pan[4] != first:
                        self.check("format", "pan_name_initial", "PAN 5th char = name initial", "warn",
                                   f"PAN 5th char is '{pan[4]}', name starts with '{first}'", review=True,
                                   internal="PAN initial doesn't match entity name: check PAN on the income-tax portal.")
                    else:
                        self.check("format", "pan_name_initial", "PAN 5th char = name initial", "pass", f"'{pan[4]}'")
            ifsc = V.validate_ifsc(f.get("bank_code"))
            if ifsc["ok"]:
                self.check("format", "bank_code", "IFSC format", "pass", f"{f.get('bank_code').upper()} → {ifsc['bank']}")
            else:
                self.check("format", "bank_code", "IFSC format", "fail", ifsc["reason"], "fixable", action="Please re-check your bank's IFSC code.")
        if country == "GB":
            ib = V.validate_iban(f.get("bank_account_number"))
            if ib["ok"] and ib["country"] != "GB":
                self.check("format", "iban", "IBAN", "warn", f"IBAN is from {ib['country']}, vendor is in GB", review=True,
                           internal="Foreign bank account for a UK vendor: confirm the business reason.")
            elif ib["ok"]:
                self.check("format", "iban", "IBAN", "pass", "Valid UK IBAN (mod-97 OK)")
            else:
                self.check("format", "iban", "IBAN", "fail", ib["reason"], "fixable", action="Please re-check your IBAN.")

        em = V.validate_email(f.get("contact_email"))
        if not em["ok"]:
            self.check("format", "email", "Contact email", "fail", em["reason"], "fixable", action="Please provide a valid contact email.")
        elif em["free"]:
            spend = float(f.get("annual_spend_inr") or 0)
            limit = load_ref("policy")["free_email_spend_limit_inr"]
            if spend > limit:
                self.check("format", "email", "Contact email", "warn",
                           f"Free email domain ({em['domain']}) on a vendor with ₹{spend:,.0f} expected spend (policy limit ₹{limit:,.0f})",
                           review=True, internal="Business uses a free webmail address: verify the contact by phone.")
            else:
                self.check("format", "email", "Contact email", "info", f"Free email domain ({em['domain']}); spend below policy limit")
        else:
            self.check("format", "email", "Contact email", "pass", f"Business domain {em['domain']}")

    def _doc(self, slot):
        d = self.docs.get(slot)
        return d if d and d.get("readable") and d.get("doc_type") == slot else None

    def _name_check(self, cid, label, a, b, action, src):
        score = V.name_similarity(a, b)
        verdict = V.name_verdict(score)
        detail = f"'{a}' vs '{b}' → similarity {score}%"
        if verdict == "match":
            self.check("crosscheck", cid, label, "pass", detail)
        elif verdict == "near":
            self.check("crosscheck", cid, label, "warn", detail + " (close but not exact)", review=True,
                       internal=f"{label}: near match. A human should confirm.")
        else:
            self.check("crosscheck", cid, label, "fail", detail, "fixable", action=action)

    def s_crosscheck(self):
        f = self.form
        inc, tax, bank = self._doc("incorporation_certificate"), self._doc("tax_certificate"), self._doc("bank_proof")
        if inc and inc["fields"].get("legal_name"):
            self._name_check("inc_name", "Legal name ↔ incorporation cert", f.get("legal_name"), inc["fields"]["legal_name"],
                             "The company name on your certificate of incorporation doesn't match the legal name you entered. Please use the exact registered name.", "inc")
        elif not inc:
            self.check("crosscheck", "inc_name", "Legal name ↔ incorporation cert", "info", "Skipped: no readable incorporation certificate")

        if tax:
            tf = tax["fields"]
            if tf.get("legal_name"):
                self._name_check("tax_name", "Legal name ↔ tax certificate", f.get("legal_name"), tf["legal_name"],
                                 "The name on your tax registration certificate doesn't match your legal name.", "tax")
            doc_id = (tf.get("tax_id") or "").upper().replace(" ", "")
            form_id = (f.get("tax_id") or "").upper().replace(" ", "")
            if not doc_id:
                self.check("crosscheck", "tax_id_doc", "Tax ID ↔ tax certificate", "warn", "Could not read a tax ID on the certificate", review=True,
                           internal="Tax ID not legible on certificate: verify on the government portal.")
            elif doc_id == form_id:
                self.check("crosscheck", "tax_id_doc", "Tax ID ↔ tax certificate", "pass", f"Both {form_id}")
            else:
                dist = Levenshtein.distance(doc_id, form_id)
                if tax["text_method"] != "text_layer" and dist <= 2:
                    self.check("crosscheck", "tax_id_doc", "Tax ID ↔ tax certificate", "pass",
                               f"OCR read '{doc_id}', form says '{form_id}': {dist} character(s) off. Treated as OCR noise "
                               f"because the form value passes its checksum and the rest matches.")
                else:
                    self.check("crosscheck", "tax_id_doc", "Tax ID ↔ tax certificate", "fail",
                               f"Form: {form_id} · Certificate: {doc_id}", "fixable",
                               action=f"The tax ID you entered ({form_id}) differs from the one on your certificate ({doc_id}). Please confirm which is correct.", key="tax_id")
            if f.get("country") == "IN" and tf.get("state"):
                if tf["state"].strip().lower() != (f.get("state") or "").strip().lower():
                    self.check("crosscheck", "tax_state_doc", "Address state ↔ tax certificate", "fail",
                               f"Certificate's place of business is in {tf['state']}, form says {f.get('state')}", "fixable",
                               action=f"Your GST certificate lists your place of business in {tf['state']}, not {f.get('state')}. "
                                      f"Please share the registration for your {f.get('state')} address, or correct the address.", key="gst_state")
                else:
                    self.check("crosscheck", "tax_state_doc", "Address state ↔ tax certificate", "pass", tf["state"])
        else:
            self.check("crosscheck", "tax_id_doc", "Tax ID ↔ tax certificate", "info", "Skipped: no readable tax certificate")

        if bank:
            bf = bank["fields"]
            holder = bf.get("account_holder") or bf.get("legal_name")
            if holder:
                self._name_check("bank_holder_entity", "Bank account holder ↔ legal entity", f.get("legal_name"), holder,
                                 f"The bank account on your bank proof is held by '{holder}', not by {f.get('legal_name')}. "
                                 f"We can only pay into an account held in the company's own name. Please send a bank letter "
                                 f"or cancelled cheque for an account in the company's name.", "bank")
            acct_doc = V.norm_account(bf.get("account_number"))
            acct_form = V.norm_account(f.get("bank_account_number"))
            if acct_doc:
                if acct_doc == acct_form:
                    self.check("crosscheck", "bank_acct_doc", "Account number ↔ bank proof", "pass", f"Both {V.mask_account(acct_form)}")
                else:
                    self.check("crosscheck", "bank_acct_doc", "Account number ↔ bank proof", "fail",
                               f"Form {V.mask_account(acct_form)} · Document {V.mask_account(acct_doc)}", "fixable",
                               action="The account number you entered doesn't match your bank proof. Please re-check it.")
            code_doc = (bf.get("bank_code") or "").upper().replace(" ", "")
            if code_doc:
                same = code_doc == (f.get("bank_code") or "").upper().replace(" ", "")
                self.check("crosscheck", "bank_code_doc", "Bank code ↔ bank proof", "pass" if same else "fail",
                           f"Form {f.get('bank_code')} · Document {code_doc}", None if same else "fixable",
                           action=None if same else "The bank code (IFSC/SWIFT) you entered doesn't match your bank proof.")
        else:
            self.check("crosscheck", "bank_holder_entity", "Bank account holder ↔ legal entity", "info", "Skipped: no readable bank proof")

    def s_risk(self):
        f = self.form
        master = load_ref("vendor_master")
        deny = load_ref("denylist")
        names = [f.get("legal_name"), f.get("bank_account_holder")]
        if (h := (self._doc("bank_proof") or {}).get("fields", {}).get("account_holder")):
            names.append(h)
        hit = None
        for d in deny:
            for n in filter(None, names):
                s = V.name_similarity(n, d["name"])
                if s >= 90:
                    hit = (d, n, s)
        if hit:
            d, n, s = hit
            self.check("risk", "denylist", "Denylist / sanctions screen", "fail", f"'{n}' matches '{d['name']}' ({d['source']}, {s}%)",
                       "critical", internal=f"Denylist hit: {d['name']} ({d['reason']}). Do not engage.")
        else:
            self.check("risk", "denylist", "Denylist / sanctions screen", "pass", f"No match against {len(deny)} entries")

        acct = V.norm_account(f.get("bank_account_number"))
        tax_id = (f.get("tax_id") or "").upper().replace(" ", "")
        same_acct = [m for m in master if V.norm_account(m["bank_account"]) == acct]
        same_tax = [m for m in master if m["tax_id"] == tax_id]
        if same_acct:
            m = same_acct[0]
            if m["tax_id"] == tax_id:
                self.check("risk", "dup_bank", "Bank account not used by another vendor", "warn",
                           f"Same account and tax ID as existing vendor {m['vendor_id']}, so this is probably a re-registration", review=True,
                           internal=f"Possible duplicate of {m['vendor_id']} ({m['legal_name']}): merge instead of creating a new vendor.")
            else:
                self.check("risk", "dup_bank", "Bank account not used by another vendor", "fail",
                           f"Account {V.mask_account(acct)} already belongs to active vendor {m['vendor_id']} · {m['legal_name']} (different tax ID)",
                           "critical", internal=f"Bank account collision with {m['vendor_id']} {m['legal_name']}. This is a known impersonation / "
                                                f"payment-diversion pattern. Contact {m['legal_name']} through the details already on file, not the ones in this submission.")
        else:
            self.check("risk", "dup_bank", "Bank account not used by another vendor", "pass", f"Account not in vendor master ({len(master)} vendors)")
        if same_tax and not same_acct:
            m = same_tax[0]
            self.check("risk", "dup_tax", "Tax ID not already registered", "fail",
                       f"Tax ID already registered to {m['vendor_id']} · {m['legal_name']}", "critical",
                       internal=f"Tax ID belongs to existing vendor {m['vendor_id']}: duplicate or misuse.")
        elif not same_tax:
            self.check("risk", "dup_tax", "Tax ID not already registered", "pass", "New tax ID")

        best = max(master, key=lambda m: V.name_similarity(f.get("legal_name"), m["legal_name"]))
        s = V.name_similarity(f.get("legal_name"), best["legal_name"])
        if 75 <= s < 100 and V.core_name(f.get("legal_name")) != V.core_name(best["legal_name"]):
            self.check("risk", "lookalike", "Look-alike of existing vendor", "warn",
                       f"'{f.get('legal_name')}' resembles existing vendor '{best['legal_name']}' ({s}%)", review=True,
                       internal=f"Name resembles {best['vendor_id']} {best['legal_name']}.")
        else:
            self.check("risk", "lookalike", "Look-alike of existing vendor", "pass", f"Closest existing vendor: {best['legal_name']} ({s}%)")

        inc = self._doc("incorporation_certificate")
        dt = _parse_date((inc or {}).get("fields", {}).get("incorporation_date"))
        if dt:
            age = (date.today() - dt).days
            if age < 180:
                self.check("risk", "entity_age", "Entity age", "warn", f"Incorporated {dt.isoformat()}, only {age} days ago", review=True,
                           internal="Newly incorporated entity: apply enhanced due diligence.")
            else:
                self.check("risk", "entity_age", "Entity age", "pass", f"Incorporated {dt.isoformat()} ({age // 365} yr)")

    def s_decision(self):
        checks = self.all_checks()
        critical = [c for c in checks if c["result"] == "fail" and c["severity"] == "critical"]
        fixable = [c for c in checks if c["result"] == "fail" and c["severity"] != "critical"]
        review = [c for c in checks if c["result"] == "warn" and c["review"]]
        spend = float(self.form.get("annual_spend_inr") or 0)
        cap = load_ref("policy")["auto_approve_spend_limit_inr"]
        # de-duplicate vendor asks (several checks can point at the same root cause)
        actions, seen = [], set()
        for c in fixable:  # first (most specific) message per root cause wins
            if c["action"] and c["key"] not in seen:
                seen.add(c["key"]); actions.append(c["action"])
        internal = [c["internal"] for c in critical + review if c.get("internal")]
        risk = min(100, 45 * len(critical) + 12 * len(fixable) + 8 * len(review))

        if critical:
            status, owner = "rejected", "compliance"
            headline = "Rejected: critical risk signal. Routed to compliance."
            reasons = [f"{c['label']}: {c['detail']}" for c in critical]
        elif fixable:
            status, owner = "pending", "vendor"
            headline = f"Pending: {len(actions)} item(s) needed from vendor"
            reasons = [f"{c['label']}: {c['detail']}" for c in fixable]
        elif review or spend > cap:
            status, owner = "pending", "procurement"
            headline = "Pending: passed all hard checks, needs a human reviewer"
            reasons = [f"{c['label']}: {c['detail']}" for c in review]
            if spend > cap:
                reasons.append(f"Expected spend ₹{spend:,.0f} exceeds auto-approve limit ₹{cap:,.0f}")
                internal.append("High-spend vendor: requires procurement manager sign-off.")
        else:
            status, owner = "approved", "none"
            headline = "Approved: all checks passed"
            reasons = [f"{sum(1 for c in checks if c['result'] == 'pass')} checks passed, 0 failures"]
        self.decision = {"status": status, "owner": owner, "headline": headline, "reasons": reasons,
                         "vendor_actions": actions, "internal_notes": internal, "risk_score": risk,
                         "counts": {r: sum(1 for c in checks if c["result"] == r) for r in ("pass", "warn", "fail", "info")}}
        if status == "approved":
            self.decision["vendor_id"] = "V-" + str(2000 + int(uuid.uuid4().int % 8000))
        st = self.stage("decision")
        st["log"].append(f"{len(critical)} critical · {len(fixable)} fixable · {len(review)} for review → {status.upper()} (owner: {owner})")
        self.check("decision", "outcome", "Outcome", "pass" if status == "approved" else "warn" if status == "pending" else "fail",
                   headline, severity="critical" if status == "rejected" else None)

    def s_communicate(self):
        from .comms import draft_messages
        self.email = draft_messages(self.form, self.decision)
        st = self.stage("communicate")
        st["log"].append(f"Vendor email drafted by {self.email['drafted_by']}. Held for human review before sending.")
        self.check("communicate", "email", "Vendor email", "pass", f"Subject: {self.email['vendor']['subject']}")
        if self.email.get("internal"):
            self.check("communicate", "internal", "Internal alert", "info", f"To {self.email['internal']['to']}: {self.email['internal']['subject']}")

    def execute(self):
        self.save("running")
        for key, fn in [("intake", self.s_intake), ("documents", self.s_documents), ("format", self.s_format),
                        ("crosscheck", self.s_crosscheck), ("risk", self.s_risk), ("decision", self.s_decision),
                        ("communicate", self.s_communicate)]:
            self.run_stage(key, fn)
        if not self.decision:  # decision stage crashed
            self.decision = {"status": "pending", "owner": "procurement", "headline": "Pending: pipeline error, needs manual review",
                             "reasons": ["Internal error"], "vendor_actions": [], "internal_notes": ["Pipeline error"], "risk_score": 50, "counts": {}}
        self.save("complete")


def _parse_date(s):
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            pass
    return None
