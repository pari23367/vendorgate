import json, os
from pathlib import Path
import pytest
os.environ["STAGE_DELAY"] = "0"
os.environ.pop("GEMINI_API_KEY", None)   # tests run the deterministic path
os.environ["DATA_DIR"] = "/tmp/vendorgate-test"
from app import pipeline, validators as V, db
db.init()

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
SCENARIOS = json.loads((SAMPLES / "scenarios.json").read_text())


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario_outcome(sc):
    files = {s: (fn, (SAMPLES / sc["id"] / fn).read_bytes()) for s, fn in sc["documents"].items()}
    run = pipeline.Run("t-" + sc["id"], sc["form"], files, "test"); run.delay = 0
    run.execute()
    assert run.decision["status"] == sc["expect"]


def test_gstin_checksum():
    assert V.validate_gstin("29AAHCN4821K1Z4")["ok"]
    assert not V.validate_gstin("29AAHCN4821K1Z5")["ok"]


def test_iban():
    assert V.validate_iban("GB33BUKB20201555555555")["ok"]
    assert not V.validate_iban("GB34BUKB20201555555555")["ok"]


def test_name_normalisation():
    assert V.name_similarity("Nimbus Logistics Pvt. Ltd.", "NIMBUS LOGISTICS PRIVATE LIMITED") >= 92
    assert V.name_similarity("Kaveri Agro Foods Pvt Ltd", "RAMESH KUMAR") < 80


def test_missing_document_is_pending():
    sc = SCENARIOS[0]
    files = {s: (fn, (SAMPLES / sc["id"] / fn).read_bytes()) for s, fn in sc["documents"].items() if s != "bank_proof"}
    run = pipeline.Run("t-missing", sc["form"], files, "test"); run.delay = 0; run.execute()
    assert run.decision["status"] == "pending" and run.decision["owner"] == "vendor"


def test_denylist_rejects():
    form = dict(SCENARIOS[0]["form"], legal_name="Blackstar Trading FZE")
    sc = SCENARIOS[0]
    files = {s: (fn, (SAMPLES / sc["id"] / fn).read_bytes()) for s, fn in sc["documents"].items()}
    run = pipeline.Run("t-deny", form, files, "test"); run.delay = 0; run.execute()
    assert run.decision["status"] == "rejected"
