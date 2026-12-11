from app.extraction.pdf_extractor import extract_invoice_data
from app.validation.invoice_validator import validate_invoice

FIELD_MAP = {
    "invoice_number": "invoice_number", "invoice_date": "invoice_date", "due_date": "due_date",
    "payment_terms_days": "payment_terms_days",
    "customer": "customer_name", "customer_address": "customer_address", "customer_vat_id": "customer_vat_id", "order_id": "order_id",
}
AMOUNT_MAP = {"net_amount": "net", "tax_amount": "tax", "total_amount": "gross"}


def extract(batch, invoice_id):
    content = (batch["dir"] / "invoices" / f"{invoice_id}.pdf").read_bytes()
    return extract_invoice_data(content)["extracted_data"]


def test_extraction_matches_printed_values_on_all_templates(batch):
    for t in batch["truths"]:
        data = extract(batch, t["invoice_id"])
        for field, truth_field in FIELD_MAP.items():
            expected = t["printed"][truth_field]
            got = int(data[field]) if field == "payment_terms_days" and data[field] else data[field]
            assert got == expected, (t["invoice_id"], field, got, expected)
        for field, truth_field in AMOUNT_MAP.items():
            assert float(data[field]) == t["printed"][truth_field], (t["invoice_id"], field)


def test_no_false_alarms_on_error_free_invoices(batch):
    for t in batch["truths"]:
        if not t["errors"]:
            result = validate_invoice(extract(batch, t["invoice_id"]))
            assert result["issue_count"] == 0, (t["invoice_id"], result["issues"])
            assert result["recommendation"] == "ready_to_send"


def test_missing_fields_are_reported(batch):
    found = 0
    for t in batch["truths"]:
        if any(e["type"] == "E1" for e in t["errors"]):
            result = validate_invoice(extract(batch, t["invoice_id"]))
            assert any(i["type"] == "missing_field" for i in result["issues"]), t["invoice_id"]
            found += 1
    assert found == 2


def test_wrong_gross_total_is_reported(batch):
    for t in batch["truths"]:
        for e in t["errors"]:
            if e["type"] == "E2" and e["location"] == "gross total":
                result = validate_invoice(extract(batch, t["invoice_id"]))
                assert any(i["type"] == "calculation_error" for i in result["issues"])


def test_changed_customer_data_is_reported(batch):
    found = 0
    for t in batch["truths"]:
        if any(e["type"] == "E5" for e in t["errors"]):
            result = validate_invoice(extract(batch, t["invoice_id"]))
            assert any(i["type"] == "customer_mismatch" for i in result["issues"]), t["invoice_id"]
            found += 1
    assert found == 2