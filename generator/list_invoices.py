"""Print an overview of the generated invoices (which errors each one contains).

Run from the project root:  python generator/list_invoices.py
Use it to pick invoices for the demo. Do not use it inside the checking system.
"""
import json
from pathlib import Path

TRUTH = Path(__file__).resolve().parent.parent / "data" / "truth"

print(f"{'invoice':14} {'tpl':3} {'level':5} {'recommendation':20} errors")
for path in sorted(TRUTH.glob("INV-*.json")):
    t = json.loads(path.read_text(encoding="utf-8"))
    errors = ", ".join(e["type"] for e in t["errors"]) or "-"
    print(f"{t['invoice_id']:14} {t['template']:3} {t['reasoning_level']:<5} {t['expected_recommendation']:20} {errors}")