import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(ROOT / "generator"))


@pytest.fixture(scope="session")
def batch(tmp_path_factory):
    """Generate the 60 test invoices into a temporary folder and return their truth data."""
    if not (ROOT / "data" / "reference" / "contracts.json").exists():
        pytest.skip("Run generator/generate_reference.py first")
    import generate

    out = tmp_path_factory.mktemp("batch")
    generate.generate_batch(out / "invoices", out / "truth")
    truths = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((out / "truth").glob("*.json"))]
    return {"dir": out, "truths": truths}