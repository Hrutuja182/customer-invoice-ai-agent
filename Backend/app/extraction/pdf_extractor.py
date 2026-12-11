"""Rule-based extraction of invoice fields from a PDF (PyMuPDF text + regular expressions).

This is the first version of the baseline extractor. It reads the text of a digital PDF
(no OCR) and finds the fields with fixed text patterns. It handles the four layouts
created by generator/generate.py (different labels, date formats and number formats).
"""
import base64
import re

try:
    import pymupdf as fitz  # PyMuPDF 1.24.3 and newer
except ImportError:  # older versions
    import fitz

DATE = r"(\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4})"
AMOUNT = r"([\d,]+\.\d{2})\s*([A-Z]{3})"

BILL_TO_LABELS = r"(?:Invoice to:|Bill to|Customer|Recipient)"
VAT_PATTERN = r"(?:VAT ID|VAT No\.|Customer VAT ID|VAT reg\.):\s*([A-Z]{2}\d{6,14})"

PATTERNS = {
    "invoice_number": r"(?m)^(?:Invoice number|Invoice No\.|Invoice #|Document no\.):?\s*(\S+)",
    "invoice_date": r"(?m)^(?:Invoice date|Date of issue|Date|Issued):?\s*" + DATE,
    "due_date": r"(?m)^(?:Due date|Payment due|Due on|Pay by):?\s*" + DATE,
    "order_id": r"(?m)^(?:Order ID|Your order|Order reference|PO / order):?\s*(\S+)",
    "payment_terms_days": r"(?m)^(?:Payment terms|Terms|Payment|Conditions):?\s*"
                          r"(?:Net |Payable within )?(\d+)\s*days",
    "net_amount": r"(?m)^(?:Net total|Subtotal|Net amount|Total net):\s*" + AMOUNT,
    "tax_amount": r"(?m)^(?:Tax|VAT|Tax amount|Total tax):\s*" + AMOUNT,
    "total_amount": r"(?m)^(?:Gross total|Total due|Amount due|Total gross):\s*" + AMOUNT,
}


def _to_iso(value: str) -> str:
    if "." in value:  # DD.MM.YYYY
        day, month, year = value.split(".")
        return f"{year}-{month}-{day}"
    return value


def _amount(value: str) -> str:
    return value.replace(",", "")


def open_pdf(content: bytes):
    try:
        return fitz.open(stream=content, filetype="pdf")
    except Exception as exc:  # damaged or unreadable PDF
        raise ValueError("The PDF could not be read.") from exc


def extract_text(document) -> str:
    return "\n".join(page.get_text() for page in document)


def render_preview(document, dpi: int = 110) -> str:
    """First page as a PNG, base64 encoded, so every browser can show it."""
    pixmap = document[0].get_pixmap(dpi=dpi)
    return base64.b64encode(pixmap.tobytes("png")).decode("ascii")


def parse_invoice_text(text: str) -> dict:
    data = {
        "invoice_number": None, "invoice_date": None, "due_date": None,
        "customer": None, "customer_address": None, "customer_vat_id": None, "order_id": None,
        "payment_terms_days": None, "net_amount": None, "tax_amount": None,
        "total_amount": None, "currency": None,
    }

    for field in ("invoice_number", "order_id"):
        match = re.search(PATTERNS[field], text)
        data[field] = match.group(1) if match else None

    for field in ("invoice_date", "due_date"):
        match = re.search(PATTERNS[field], text)
        data[field] = _to_iso(match.group(1)) if match else None

    match = re.search(PATTERNS["payment_terms_days"], text)
    data["payment_terms_days"] = match.group(1) if match else None

    for field in ("net_amount", "tax_amount", "total_amount"):
        match = re.search(PATTERNS[field], text)
        if match:
            data[field] = _amount(match.group(1))
            if field == "total_amount":
                data["currency"] = match.group(2)

    # The customer name is the line after the "bill to" label. The customer's VAT ID is the
    # first VAT ID that follows that label (the seller's VAT ID is printed before it).
    bill_to = re.search(r"(?m)^" + BILL_TO_LABELS + r"\s*\n([^\n]+)(?:\n([^\n]+))?", text)
    if bill_to:
        data["customer"] = bill_to.group(1).strip()
        # The address is the next line; it ends with the country code, e.g. "..., Berlin, DE".
        candidate = (bill_to.group(2) or "").strip()
        if re.fullmatch(r".+,\s*[A-Z]{2}", candidate):
            data["customer_address"] = candidate
        vat = re.search(VAT_PATTERN, text[bill_to.end():])
        data["customer_vat_id"] = vat.group(1) if vat else None
    return data


def extract_invoice_data(content: bytes) -> dict:
    document = open_pdf(content)
    text = extract_text(document)
    if not text.strip():
        raise ValueError("No text found in the PDF. Scanned documents are not supported.")
    return {
        "page_count": document.page_count,
        "extracted_data": parse_invoice_text(text),
        "preview_image": render_preview(document),
    }