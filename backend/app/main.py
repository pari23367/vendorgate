import json, threading, uuid
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import os as _os
def _load_env():
    p = Path(__file__).resolve().parents[1] / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    _os.environ.setdefault(k.strip(), v.strip())
_load_env()

from . import db, llm, pipeline
from .pipeline import Run, DOC_SLOTS, STAGES, load_ref

BASE = Path(__file__).resolve().parents[1]
SAMPLES = BASE / "samples"
DIST = BASE.parent / "frontend" / "dist"
MAX_FILE = 10 * 1024 * 1024

app = FastAPI(title="VendorGate: vendor onboarding automation")
db.init()


def _scenarios():
    return json.loads((SAMPLES / "scenarios.json").read_text())


def _start(form, files, source, parent_id=None, background=True, delay=None):
    run = Run(uuid.uuid4().hex[:10], form, files, source)
    run.parent_id = parent_id
    if delay is not None:
        run.delay = delay
    for slot, (name, data) in files.items():
        db.store_file(run.id, slot, name, data)
    run.save("queued")
    if background:
        threading.Thread(target=run.execute, daemon=True).start()
    else:
        run.execute()
    return run.id


def seed():
    """Populate the dashboard on a fresh deploy (Render's disk is ephemeral)."""
    if db.count() > 0:
        return
    for sc in _scenarios():
        files = {slot: (fn, (SAMPLES / sc["id"] / fn).read_bytes()) for slot, fn in sc["documents"].items()}
        _start(sc["form"], files, f"sample: {sc['title']} (seeded)", background=False, delay=0)


@app.on_event("startup")
def _startup():
    threading.Thread(target=seed, daemon=True).start()


@app.get("/api/health")
def health():
    return {"ok": True, "gemini": llm.enabled(), "runs": db.count()}


@app.get("/api/meta")
def meta():
    return {"stages": [{"key": k, "name": n, "desc": d} for k, n, d in STAGES], "doc_slots": DOC_SLOTS,
            "gemini": llm.enabled(), "stage_delay": pipeline.STAGE_DELAY}


@app.get("/api/samples")
def samples():
    return _scenarios()


@app.get("/api/samples/{sid}/{slot}")
def sample_doc(sid: str, slot: str):
    sc = next((s for s in _scenarios() if s["id"] == sid), None)
    if not sc or slot not in sc["documents"]:
        raise HTTPException(404)
    return FileResponse(SAMPLES / sid / sc["documents"][slot], media_type="application/pdf", filename=sc["documents"][slot], content_disposition_type="inline")


@app.get("/api/fixes/{name}")
def fix_doc(name: str):
    p = (SAMPLES / "fixes" / name).resolve()
    if p.parent != (SAMPLES / "fixes").resolve() or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="application/pdf", filename=name, content_disposition_type="inline")


@app.get("/api/reference")
def reference():
    return {"vendor_master": load_ref("vendor_master"), "denylist": load_ref("denylist"), "policy": load_ref("policy")}


@app.post("/api/runs")
async def create_run(submission: str = Form(...), source: str = Form("manual"), parent_id: str = Form(None),
                     incorporation_certificate: UploadFile = File(None), tax_certificate: UploadFile = File(None),
                     bank_proof: UploadFile = File(None)):
    try:
        form = json.loads(submission)
        assert isinstance(form, dict)
    except Exception:
        raise HTTPException(400, "submission must be a JSON object")
    files = {}
    for slot, up in [("incorporation_certificate", incorporation_certificate), ("tax_certificate", tax_certificate), ("bank_proof", bank_proof)]:
        if up is not None and up.filename:
            data = await up.read()
            if len(data) > MAX_FILE:
                raise HTTPException(413, f"{slot} is larger than 10 MB")
            if data:
                files[slot] = (up.filename, data)
    return {"id": _start(form, files, source, parent_id)}


@app.get("/api/runs")
def runs():
    rows = db.list_runs()
    stats = {"total": len(rows)}
    for st in ("approved", "pending", "rejected"):
        stats[st] = sum(1 for r in rows if r["outcome"] == st)
    done = [r for r in rows if r["status"] == "complete"]
    stats["auto_resolved"] = sum(1 for r in done if r["outcome"] == "approved" or r["owner"] == "vendor")
    stats["avg_ms"] = int(sum(r["duration_ms"] or 0 for r in done) / len(done)) if done else 0
    return {"runs": rows, "stats": stats}


@app.get("/api/runs/{rid}")
def run(rid: str):
    r = db.get_run(rid)
    if not r:
        raise HTTPException(404)
    return r


@app.post("/api/runs/{rid}/send")
def send_vendor_email(rid: str):
    """Mark the drafted vendor email as released by a human reviewer.

    Nothing is actually transmitted: the point is the audit trail. Who released
    which draft, and when, is the step a buyer needs to be able to evidence.
    """
    email = db.mark_email_sent(rid)
    if email is None:
        raise HTTPException(404, "no drafted email for this run")
    return {"ok": True, "email": email}


@app.get("/api/runs/{rid}/files/{slot}")
def run_file(rid: str, slot: str):
    p = db.get_file(rid, slot)
    if not p:
        raise HTTPException(404)
    mt = "application/pdf" if p.suffix.lower() == ".pdf" else None
    return FileResponse(p, media_type=mt, filename=p.name.split("__", 1)[1], content_disposition_type="inline")


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
