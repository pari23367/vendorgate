# VendorGate: vendor onboarding, from submission to decision

A vendor submits a form and three documents. The process reads the documents, validates them, cross-checks them against the form, screens for risk, and returns **approved / pending / rejected** with every step visible. For anything not approved, it drafts the message back to the vendor (plus an internal alert when compliance or procurement needs to act).

**Design principle: the AI reads and writes, the rules decide.** Gemini (optional) extracts fields from messy or scanned documents and polishes emails. The decision itself is deterministic, explainable rules, because an approval to pay someone has to be auditable and repeatable.

## Process map

```
Submission (form + 3 docs)
  1 Intake         required fields per country · all docs present
  2 Read docs      PDF text layer → OCR if scanned → Gemini/rules extraction · classify doc type
  3 Format         tax ID right for country · GSTIN checksum/state/PAN · PAN entity type · IFSC · IBAN mod-97 · email
  4 Cross-check    form ↔ docs: names (normalised fuzzy), tax ID (OCR tolerance), state, account no., bank code,
                   bank holder = legal entity
  5 Risk           denylist · bank account already used by another vendor · tax ID reuse · look-alike name ·
                   entity < 180 days · free email on high spend
  6 Decide         critical fail → REJECTED (compliance) · fixable fail → PENDING (vendor)
                   review flags / spend > cap → PENDING (procurement) · else APPROVED
  7 Communicate    one ask per root cause · rejection never reveals risk signals · draft, human sends
```

## Demo scenarios (built in)
| Scenario | What it tests | Outcome |
|---|---|---|
| Clean Indian vendor | Happy path; "Pvt. Ltd." vs "Private Limited" normalisation | Approved |
| Bank account in a person's name | Cheque is the director's personal account, so a third-party payment risk | Pending (vendor) |
| Scanned GST cert, wrong state | OCR path; GSTIN valid but registered in Maharashtra, address in Delhi; OCR misreads 1 char and is tolerated | Pending (vendor) |
| Look-alike vendor reusing a bank account | Account belongs to existing vendor "Orion Supplies"; new entity, gmail | Rejected (compliance) |
| UK vendor, wrong-country tax ID + wrong doc | Indian GSTIN entered for a UK company; invoice uploaded as bank proof; suggests the VAT no. from their own certificate | Pending (vendor) |

**Resubmission loop:** open the Kaveri run → *Edit & resubmit* → upload `samples/fixes/kaveri_company_bank_letter.pdf` as bank proof, set account number `001505008877` → **Approved**.

## Run in VS Code
1. Open the `vendorgate` folder in VS Code (install the Python extension if prompted).
2. `Ctrl+Shift+P` → **Tasks: Run Task** → **1. Setup (first time only)**
3. Copy `backend/.env.example` → `backend/.env`, paste your Gemini key (optional).
4. **Tasks: Run Task** → **2. Run VendorGate**, or press **F5** to run with the debugger → open http://localhost:8000
5. If VS Code asks for a Python interpreter, pick `backend/venv`.

## Run locally (terminal)
```bash
cd backend && pip install -r requirements.txt     # also needs: tesseract-ocr (apt / brew install tesseract)
cd ../frontend && npm install && npm run build
cd ../backend && uvicorn app.main:app --port 8000  # open http://localhost:8000
# optional: export GEMINI_API_KEY=...   (without it, runs in Rules + OCR mode)
pytest -q tests                                    # 10 tests incl. every scenario's expected outcome
```
UI dev mode: `cd frontend && npm run dev` (proxies /api to :8000).

## Deploy on Render (free)
1. Push this folder to a GitHub repo.
2. Render → **New → Blueprint** → pick the repo (it reads `render.yaml` and builds the `Dockerfile`).
3. In the service's **Environment**, set `GEMINI_API_KEY` (from aistudio.google.com).
4. Open the URL → `/api/health` should show `"gemini": true`.

Notes: free instances sleep after ~15 min idle. Open the URL a minute before any demo. The disk is ephemeral, so run history resets on restart; the 5 scenarios are auto-seeded so the dashboard is never empty.

## Config
| Env var | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | none | Enables Gemini extraction + email polish |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Falls back to `gemini-flash-lite-latest`, then `gemini-3.1-flash-lite` |
| `STAGE_DELAY` | `0.6` | Seconds per stage so the live view is watchable; `0` for full speed |

Reference data (vendor master, denylist, thresholds): `backend/data/reference/*.json`.

## Assumptions (made deliberately)
- Vendors come in through a portal form and three PDFs; India is the primary market, with UK/US supported for tax and bank format rules.
- Vendor master and denylist are JSON stand-ins for an ERP table and a sanctions API.
- Statuses: pending is split by **owner** (vendor vs procurement), because "pending" means different work for different people.
- Rejections are sent to compliance and the vendor email stays neutral, since revealing the signal teaches fraudsters what to change.
- Emails are drafts until a human sends them (human-in-the-loop on anything outbound).

## What I'd build next
Live GSTIN/VAT lookups (GST portal, HMRC VIES), penny-drop bank verification, a vendor-facing portal for resubmission, reviewer approve/override with audit log, Postgres instead of SQLite.
