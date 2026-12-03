"""SQLite persistence for runs + uploaded files."""
import json, os, sqlite3, threading, time
from pathlib import Path

DATA = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parents[1] / "data" / "runtime"))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / "runs.db"
FILES = DATA / "files"
FILES.mkdir(exist_ok=True)
_lock = threading.Lock()


def conn():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, created_at REAL, updated_at REAL, status TEXT, source TEXT,
            vendor_name TEXT, country TEXT, outcome TEXT, owner TEXT, risk INTEGER, duration_ms INTEGER,
            form TEXT, stages TEXT, docs TEXT, decision TEXT, email TEXT, parent_id TEXT)""")


def save_run(run, status):
    d = run.decision or {}
    docs = {k: {kk: vv for kk, vv in v.items() if kk != "text_preview"} | {"text_preview": v.get("text_preview", "")[:600]}
            for k, v in run.docs.items()}
    row = (run.id, run.t0, time.time(), status, run.source, run.form.get("legal_name"), run.form.get("country"),
           d.get("status"), d.get("owner"), d.get("risk_score"), int((time.time() - run.t0) * 1000),
           json.dumps(run.form), json.dumps(run.stages), json.dumps(docs), json.dumps(run.decision), json.dumps(run.email),
           getattr(run, "parent_id", None))
    with _lock, conn() as c:
        c.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", row)


def _row(r, full=True):
    out = dict(r)
    for k in ("form", "stages", "docs", "decision", "email"):
        if full:
            out[k] = json.loads(out[k]) if out[k] else None
        else:
            out.pop(k, None)
    return out


def get_run(run_id):
    with conn() as c:
        r = c.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    return _row(r) if r else None


def list_runs(limit=200):
    with conn() as c:
        rows = c.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        x = _row(r, full=False)
        # a run still in flight stores the string "null", which is truthy,
        # so json.loads gives None rather than a dict: hence the "or {}"
        dec = (json.loads(r["decision"]) if r["decision"] else None) or {}
        x["headline"] = dec.get("headline")
        x["counts"] = dec.get("counts")
        out.append(x)
    return out


def count():
    with conn() as c:
        return c.execute("SELECT COUNT(*) FROM runs").fetchone()[0]


def mark_email_sent(run_id, by="reviewer"):
    """Record that a human released the drafted email.

    Stored inside the existing email JSON blob rather than a new column, so the
    runs table needs no migration. First send wins: re-posting is a no-op, which
    keeps the audit line honest if the button is clicked twice.
    """
    with _lock, conn() as c:
        row = c.execute("SELECT email FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row or not row["email"]:
            return None
        email = json.loads(row["email"])
        if not email.get("sent_at"):
            email["sent_at"] = time.time()
            email["sent_by"] = by
            c.execute("UPDATE runs SET email=?, updated_at=? WHERE id=?",
                      (json.dumps(email), time.time(), run_id))
        return email


def store_file(run_id, slot, filename, data):
    d = FILES / run_id; d.mkdir(exist_ok=True)
    safe = "".join(ch for ch in filename if ch.isalnum() or ch in "._-")[:80] or "file"
    p = d / f"{slot}__{safe}"
    p.write_bytes(data)
    return p


def get_file(run_id, slot):
    d = FILES / run_id
    if not d.exists():
        return None
    for p in d.iterdir():
        if p.name.startswith(slot + "__"):
            return p
    return None
