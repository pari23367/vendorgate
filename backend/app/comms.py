"""Vendor + internal messages. Templates are the source of truth; Gemini (optional) only rewrites tone.
Rejections never reveal internal risk signals to the vendor (tipping off a fraudster helps them retry)."""
import os
from . import llm

AP_TEAM = os.getenv("AP_TEAM_NAME", "Vendor Onboarding Team")
COMPLIANCE = os.getenv("COMPLIANCE_EMAIL", "compliance@yourco.example")
PROCUREMENT = os.getenv("PROCUREMENT_EMAIL", "procurement-review@yourco.example")


def _template(form, d):
    name, contact = form.get("legal_name", "your company"), (form.get("contact_name") or "there").split()[0]
    st = d["status"]
    if st == "approved":
        return (f"Welcome aboard: {name} is approved as a vendor",
                f"Hi {contact},\n\nGood news: {name} has been approved as a vendor (vendor ID {d.get('vendor_id')}). "
                f"Your bank details have been verified and you can now be issued purchase orders.\n\n"
                f"Please quote your vendor ID on all invoices.\n\nBest regards,\n{AP_TEAM}")
    if st == "pending" and d["owner"] == "vendor":
        items = "\n".join(f"  {i}. {a}" for i, a in enumerate(d["vendor_actions"], 1))
        return (f"Action needed: {len(d['vendor_actions'])} item(s) to complete onboarding for {name}",
                f"Hi {contact},\n\nThanks for submitting {name}'s onboarding details. Before we can set you up for payment, "
                f"we need the following:\n\n{items}\n\nYou can reply to this email with the corrected details or documents. "
                f"There's no need to resubmit the whole form. Just send these items.\n\nBest regards,\n{AP_TEAM}")
    if st == "pending":
        return (f"Your onboarding for {name} is under review",
                f"Hi {contact},\n\nThanks for submitting {name}'s details. Your documents are complete and our team is "
                f"doing a final review. We'll be in touch within 2 business days and don't need anything else from you right now."
                f"\n\nBest regards,\n{AP_TEAM}")
    return (f"Update on your vendor registration for {name}",
            f"Hi {contact},\n\nThank you for your interest in working with us. After reviewing your submission, we're unable "
            f"to proceed with vendor registration at this time.\n\nIf you believe this is in error, please contact your "
            f"business sponsor at our company.\n\nBest regards,\n{AP_TEAM}")


def _internal(form, d):
    if d["owner"] == "compliance":
        to, subj = COMPLIANCE, f"[RISK] Vendor onboarding rejected: {form.get('legal_name')}"
    elif d["owner"] == "procurement":
        to, subj = PROCUREMENT, f"[REVIEW] Vendor needs sign-off: {form.get('legal_name')}"
    else:
        return None
    body = "Automated onboarding flagged this submission.\n\nReasons:\n" + "\n".join(f"- {r}" for r in d["reasons"]) + \
           "\n\nRecommended actions:\n" + "\n".join(f"- {n}" for n in d["internal_notes"]) + \
           f"\n\nRisk score: {d['risk_score']}/100"
    return {"to": to, "subject": subj, "body": body}


def draft_messages(form, d):
    subject, body = _template(form, d)
    drafted_by = "template"
    if llm.enabled() and d["status"] in ("pending", "approved"):
        try:
            prompt = (
                "Rewrite this vendor email so it is warm, clear and concise. Keep EVERY numbered item and its meaning; "
                "keep the vendor ID if present; do not add new requests, deadlines or promises; do not mention fraud, risk scores "
                "or internal checks. Return only the email body, plain text, no subject line.\n\n" + body)
            text, model, _ = llm.gemini_text(prompt)
            if d["status"] == "approved" or all(a[:25] in text or str(i) + "." in text for i, a in enumerate(d["vendor_actions"], 1)):
                body, drafted_by = text.strip(), f"gemini ({model}), checked against template"
        except Exception:
            pass
    return {
        "drafted_by": drafted_by,
        "vendor": {"to": form.get("contact_email"), "subject": subject, "body": body},
        "internal": _internal(form, d),
        "requires_human_send": True,
    }
