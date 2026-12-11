from collections import Counter

try:
    import pymupdf as fitz
except ImportError:
    import fitz


def pdf_text(batch, invoice_id):
    document = fitz.open(batch["dir"] / "invoices" / f"{invoice_id}.pdf")
    return "\n".join(page.get_text() for page in document).replace(",", "")


def test_batch_size_and_levels(batch):
    truths = batch["truths"]
    assert len(truths) == 60
    levels = Counter(t["reasoning_level"] for t in truths)
    assert levels == {1: 25, 2: 20, 3: 15}


def test_about_half_are_error_free(batch):
    clean = sum(1 for t in batch["truths"] if not t["errors"])
    assert 25 <= clean <= 35


def test_every_error_type_is_present(batch):
    types = {e["type"] for t in batch["truths"] for e in t["errors"]}
    assert types == {f"E{i}" for i in range(1, 12)}


def test_all_templates_are_used(batch):
    assert {t["template"] for t in batch["truths"]} == {"A", "B", "C", "D"}


def test_each_order_is_invoiced_once_except_duplicates(batch):
    orders = Counter(t["order_id"] for t in batch["truths"]
                     if not any(e["type"] == "E7" for e in t["errors"]))
    assert max(orders.values()) == 1


def test_duplicates_refer_to_an_earlier_invoice(batch):
    ids = [t["invoice_id"] for t in batch["truths"]]
    for t in batch["truths"]:
        for e in t["errors"]:
            if e["type"] == "E7":
                assert ids.index(e["original_invoice_id"]) < ids.index(t["invoice_id"])


def test_clean_invoices_show_their_number_and_total(batch):
    for t in batch["truths"]:
        if t["errors"]:
            continue
        text = pdf_text(batch, t["invoice_id"])
        assert t["fields"]["invoice_number"] in text
        assert f"{t['fields']['gross']:.2f}" in text


def test_recommendation_follows_the_rule(batch):
    for t in batch["truths"]:
        types = {e["type"] for e in t["errors"]}
        if not types:
            expected = "ready_to_send"
        elif types <= {"E2", "E3", "E4", "E5", "E6", "E9", "E10"}:
            expected = "needs_correction"
        else:
            expected = "needs_human_review"
        assert t["expected_recommendation"] == expected


def test_error_entries_are_internally_consistent(batch):
    for t in batch["truths"]:
        for e in t["errors"]:
            if e["type"] == "E11":
                assert round(e["found_gross"] - e["expected_gross"], 2) == round(e["difference"], 2)
                assert e["difference"] > 0
            if e["type"] in {"E3", "E9"}:
                assert e["expected"] != e["found"]