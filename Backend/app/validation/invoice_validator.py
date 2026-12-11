"""Three simple checks on the extracted invoice data (first version of the baseline).

1. Mandatory fields are present.
2. Net + tax equals the total.
3. The customer exists in the master data and its VAT ID matches.
"""
import json
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

# Backend/app/validation/invoice_validator.py -> project root is three levels up from "app"
PROJECT_ROOT = Path(__file__).resolve().parents[3]
CUSTOMERS_FILE = PROJECT_ROOT / "data" / "reference" / "customers.json"

MANDATORY_FIELDS = {
    "invoice_number": "invoice number",
    "invoice_date": "invoice date",
    "customer": "customer name",
    "customer_address": "customer address",
    "customer_vat_id": "customer VAT ID",
    "order_id": "order ID",
    "payment_terms_days": "payment terms",
    "total_amount": "total amount",
}

# Issue types that a person has to look at. All other issue types can be corrected.
HUMAN_REVIEW_TYPES = {"missing_field", "unknown_customer"}


@lru_cache(maxsize=1)
def load_customers() -> list[dict]:
    if not CUSTOMERS_FILE.exists():
        raise FileNotFoundError(
            f"Master data not found: {CUSTOMERS_FILE}. Run generator/generate_reference.py first."
        )
    return json.loads(CUSTOMERS_FILE.read_text(encoding="utf-8"))


def _decimal(value):
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError):
        return None


def check_mandatory_fields(data: dict) -> list[dict]:
    return [
        {"type": "missing_field", "field": field,
         "message": f"The {label} could not be found on the invoice."}
        for field, label in MANDATORY_FIELDS.items() if not data.get(field)
    ]


def check_totals(data: dict) -> list[dict]:
    net, tax, total = (_decimal(data.get(k)) for k in ("net_amount", "tax_amount", "total_amount"))
    if None in (net, tax, total):
        return []  # missing values are reported by the mandatory field check
    if net + tax != total:
        return [{"type": "calculation_error", "field": "total_amount",
                 "message": f"Net {net} + tax {tax} = {net + tax}, but the invoice shows {total}."}]
    return []


def check_customer(data: dict) -> list[dict]:
    name = (data.get("customer") or "").strip()
    if not name:
        return []  # reported by the mandatory field check
    matches = [c for c in load_customers() if c["name"].strip().lower() == name.lower()]
    if not matches:
        return [{"type": "unknown_customer", "field": "customer",
                 "message": f"Customer '{name}' is not in the customer master data."}]
    master = matches[0]
    issues = []
    vat_id = data.get("customer_vat_id")
    if vat_id and vat_id != master["vat_id"]:
        issues.append({"type": "customer_mismatch", "field": "customer_vat_id",
                       "message": f"VAT ID {vat_id} differs from the master data ({master['vat_id']})."})
    address = data.get("customer_address")
    if address and address != master["address"]:
        issues.append({"type": "customer_mismatch", "field": "customer_address",
                       "message": f"Address '{address}' differs from the master data ('{master['address']}')."})
    return issues


CHECKS = [
    ("mandatory_fields", "All mandatory fields are present", check_mandatory_fields),
    ("totals", "Net + tax equals the total", check_totals),
    ("customer", "Customer matches the master data", check_customer),
]


def validate_invoice(data: dict) -> dict:
    issues, checks = [], []
    for name, description, check in CHECKS:
        found = check(data)
        issues.extend(found)
        checks.append({"name": name, "description": description, "passed": not found})

    if not issues:
        recommendation = "ready_to_send"
    elif any(issue["type"] in HUMAN_REVIEW_TYPES for issue in issues):
        recommendation = "needs_human_review"
    else:
        recommendation = "needs_correction"

    return {
        "recommendation": recommendation,
        "issues": issues,
        "issue_count": len(issues),
        "checks": checks,
    }