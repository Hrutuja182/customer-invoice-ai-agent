"""Create the artificial test invoices (PDF) and their truth files.

Run from the project root, after generate_reference.py:
    python generator/generate.py

It creates 60 invoices: 25 level 1, 20 level 2, 15 level 3, about half error-free,
laid out in 4 different templates. For every invoice it writes a truth file
(see docs/truth_format.md). The system under test never reads the truth files.
"""
import copy
import json
import random
import re
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "data" / "reference"
INVOICES = ROOT / "data" / "invoices"
TRUTH = ROOT / "data" / "truth"

SEED = 7
START_DATE = date(2026, 10, 1)

SELLER = {
    "name": "Example Supplies GmbH",
    "address": "Hauptstrasse 1, 10117 Berlin, DE",
    "vat_id": "DE111222333",
}

OMITTABLE = ["invoice_date", "invoice_number", "customer_vat_id",
             "customer_address", "payment_terms", "order_id"]

ERROR_LEVEL = {"E1": 1, "E2": 1, "E3": 1, "E4": 1, "E5": 1, "E6": 1, "E7": 1,
               "E8": 2, "E9": 2, "E10": 2, "E11": 3}
NEEDS_CORRECTION = {"E2", "E3", "E4", "E5", "E6", "E9", "E10"}


# ---------------------------------------------------------------- helpers

def money(value) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def load_by_id(filename: str, key: str) -> dict:
    items = json.loads((REF / filename).read_text(encoding="utf-8"))
    return {item[key]: item for item in items}


def expected_unit_price(product, contract) -> Decimal:
    """Business rule: contract special price, otherwise list price minus contract discount."""
    special = contract["special_prices"].get(product["product_id"])
    if special is not None:
        return money(Decimal(str(special)))
    discount = Decimal(str(contract["discount_percent"])) / 100
    return money(Decimal(str(product["unit_price"])) * (1 - discount))


def recompute(inv: dict) -> None:
    for line in inv["lines"]:
        line["net"] = money(line["unit_price"] * line["quantity"])
        line["tax"] = money(line["net"] * line["tax_rate"])
    inv["net"] = sum((l["net"] for l in inv["lines"]), Decimal("0"))
    inv["tax"] = sum((l["tax"] for l in inv["lines"]), Decimal("0"))
    inv["gross"] = inv["net"] + inv["tax"]


def build_invoice(order, customer, contract, products, invoice_number, invoice_date) -> dict:
    """Build a correct invoice. The customer and contract may differ from the order's
    own customer (used for error E8)."""
    reverse_charge = customer["tax_status"] == "reverse_charge"
    lines = []
    for position, line in enumerate(order["lines"], start=1):
        product = products[line["product_id"]]
        lines.append({
            "position": position,
            "product_id": product["product_id"],
            "description": product["name"],
            "quantity": line["quantity"],
            "list_price": money(Decimal(str(product["unit_price"]))),
            "unit_price": expected_unit_price(product, contract),
            "tax_rate": Decimal("0") if reverse_charge else Decimal(str(product["tax_rate"])),
            "product_rate": Decimal(str(product["tax_rate"])),
        })
    inv = {
        "invoice_number": invoice_number,
        "invoice_date": invoice_date,
        "payment_terms_days": contract["payment_terms_days"],
        "order_id": order["order_id"],
        "contract_id": contract["contract_id"],
        "customer": dict(customer),
        "lines": lines,
        "reverse_charge": reverse_charge,
        "note_reverse": reverse_charge,
        "omit": set(),
    }
    inv["due_date"] = invoice_date + timedelta(days=inv["payment_terms_days"])
    recompute(inv)
    return inv


# ---------------------------------------------------------------- error injection
# Each function changes the "shown" invoice (what is printed on the PDF) and returns
# the error entry for the truth file. The "correct" invoice stays untouched.

def inject_e1(shown, correct, rng, ctx):
    field = rng.choice(OMITTABLE)
    shown["omit"].add(field)
    return {"type": "E1", "missing_field": field}


def inject_e2(shown, correct, rng, ctx):
    if rng.random() < 0.5:
        line = rng.choice(shown["lines"])
        expected = line["net"]
        delta = max(money(expected * Decimal("0.1")), Decimal("1.00"))
        line["net"] = expected + delta
        return {"type": "E2", "location": f"line {line['position']} net",
                "expected": float(expected), "found": float(line["net"])}
    expected = shown["gross"]
    delta = max(money(expected * Decimal("0.02")), Decimal("5.00"))
    shown["gross"] = expected + delta
    return {"type": "E2", "location": "gross total",
            "expected": float(expected), "found": float(shown["gross"])}


def inject_e3(shown, correct, rng, ctx):
    line = rng.choice(shown["lines"])
    expected = line["unit_price"]
    found = expected
    while found == expected:
        found = money(expected * Decimal(str(rng.choice([0.7, 0.8, 1.15, 1.25, 1.3]))))
    line["unit_price"] = found
    recompute(shown)
    chain = [f"product {line['product_id']} -> list price {line['list_price']}"]
    if expected != line["list_price"]:
        chain.append(f"contract {shown['contract_id']} -> expected unit price {expected}")
    return {"type": "E3", "line": line["position"], "expected": float(expected),
            "found": float(found), "lookup_chain": chain}


def inject_e4(shown, correct, rng, ctx):
    line = rng.choice(shown["lines"])
    expected = line["tax_rate"]
    found = Decimal("0.07") if expected == Decimal("0.19") else Decimal("0.19")
    line["tax_rate"] = found
    recompute(shown)
    return {"type": "E4", "line": line["position"], "expected_rate": float(expected),
            "found_rate": float(found),
            "lookup_chain": [f"product {line['product_id']} -> tax_rate {expected}"]}


def inject_e5(shown, correct, rng, ctx):
    customer = shown["customer"]
    if rng.random() < 0.5:
        expected = customer["vat_id"]
        found = expected[:-3] + "".join(rng.choice("0123456789") for _ in range(3))
        while found == expected:
            found = expected[:-3] + "".join(rng.choice("0123456789") for _ in range(3))
        customer["vat_id"] = found
        return {"type": "E5", "field": "vat_id", "expected": expected, "found": found}
    expected = customer["address"]
    match = re.search(r"\d+", expected)
    changed = str(int(match.group()) + rng.randint(1, 9))
    found = expected[:match.start()] + changed + expected[match.end():]
    customer["address"] = found
    return {"type": "E5", "field": "address", "expected": expected, "found": found}


def inject_e6(shown, correct, rng, ctx):
    expected = shown["payment_terms_days"]
    found = rng.choice([d for d in (14, 30, 45, 60) if d != expected])
    shown["payment_terms_days"] = found
    shown["due_date"] = shown["invoice_date"] + timedelta(days=found)
    return {"type": "E6", "expected_days": expected, "found_days": found,
            "lookup_chain": [f"customer {correct['customer']['customer_id']} -> contract "
                             f"{correct['contract_id']} -> payment_terms_days {expected}"]}


def inject_e9(shown, correct, rng, ctx):
    candidates = [l for l in shown["lines"] if l["unit_price"] != l["list_price"]]
    line = rng.choice(candidates)
    expected = line["unit_price"]
    line["unit_price"] = line["list_price"]
    recompute(shown)
    return {"type": "E9", "line": line["position"], "expected": float(expected),
            "found": float(line["list_price"]),
            "lookup_chain": [f"customer {correct['customer']['customer_id']} -> contract {correct['contract_id']}",
                             "discount percent or special price",
                             f"product {line['product_id']} list price {line['list_price']}",
                             f"expected unit price {expected}"]}


def inject_e10(shown, correct, rng, ctx):
    if shown["reverse_charge"]:
        for line in shown["lines"]:
            line["tax_rate"] = line["product_rate"]
        shown["note_reverse"] = False
        expected, found = "0% tax with reverse-charge note", "product tax rates, no note"
    else:
        for line in shown["lines"]:
            line["tax_rate"] = Decimal("0")
        expected, found = "product tax rates", "0% tax"
    recompute(shown)
    return {"type": "E10", "expected_treatment": expected, "found_treatment": found,
            "lookup_chain": [f"customer {correct['customer']['customer_id']} -> tax_status "
                             f"{correct['customer']['tax_status']}", "required tax treatment"]}


def inject_e11(shown, correct, rng, ctx):
    line = rng.choice(shown["lines"])
    line["quantity"] = line["quantity"] + rng.choice([5, 10, 20])
    recompute(shown)
    expected_gross, found_gross = correct["gross"], shown["gross"]
    return {"type": "E11", "line": line["position"], "expected_gross": float(expected_gross),
            "found_gross": float(found_gross), "difference": float(found_gross - expected_gross),
            "lookup_chain": [f"order {correct['order_id']} -> order lines",
                             f"customer {correct['customer']['customer_id']} -> contract {correct['contract_id']} "
                             "and tax_status",
                             "product list prices and tax rates", "expected net, tax and gross"]}


INJECTORS = {"E1": inject_e1, "E2": inject_e2, "E3": inject_e3, "E4": inject_e4,
             "E5": inject_e5, "E6": inject_e6, "E9": inject_e9, "E10": inject_e10,
             "E11": inject_e11}


# ---------------------------------------------------------------- templates

TEMPLATES = {
    "A": {
        "font": ("Helvetica", "Helvetica-Bold"), "title": None, "seller": ("l", 50),
        "customer_x": 50, "meta": ("inline", 350), "date_fmt": "iso", "thousands": False,
        "rate_fmt": "{:.0f}", "terms_fmt": "{d} days",
        "reverse_note": "Reverse charge",
        "labels": {"bill_to": "Invoice to:", "vat": "VAT ID", "seller_vat": "VAT ID", "invoice_number": "Invoice number",
                   "invoice_date": "Invoice date", "due_date": "Due date", "order_id": "Order ID",
                   "payment_terms": "Payment terms", "net_total": "Net total", "tax_total": "Tax",
                   "gross_total": "Gross total"},
        "columns": [("pos", "Pos", 50, "l"), ("description", "Description", 80, "l"),
                    ("qty", "Qty", 290, "l"), ("unit_price", "Unit price", 330, "l"),
                    ("tax_rate", "Tax %", 400, "l"), ("net", "Net", 450, "l")],
    },
    "B": {
        "font": ("Helvetica", "Helvetica-Bold"), "title": "INVOICE", "seller": ("r", 545),
        "customer_x": 50, "meta": ("columns", 50, 190), "date_fmt": "dmy", "thousands": True,
        "rate_fmt": "{:.0f}%", "terms_fmt": "Net {d} days",
        "reverse_note": "Reverse charge - VAT to be accounted for by the recipient",
        "labels": {"bill_to": "Bill to", "vat": "VAT No.", "seller_vat": "VAT No.", "invoice_number": "Invoice No.",
                   "invoice_date": "Date", "due_date": "Payment due", "order_id": "Your order",
                   "payment_terms": "Terms", "net_total": "Subtotal", "tax_total": "VAT",
                   "gross_total": "Total due"},
        "columns": [("pos", "Pos", 50, "l"), ("product_id", "Item no.", 80, "l"),
                    ("description", "Description", 150, "l"), ("qty", "Qty", 360, "r"),
                    ("unit_price", "Price", 430, "r"), ("tax_rate", "VAT %", 480, "r"),
                    ("net", "Amount", 545, "r")],
    },
    "C": {
        "font": ("Times-Roman", "Times-Bold"), "title": None, "seller": ("c", 297),
        "customer_x": 50, "meta": ("columns", 330, 440), "date_fmt": "dmy", "thousands": False,
        "rate_fmt": "{:.0f} %", "terms_fmt": "Payable within {d} days",
        "reverse_note": "VAT reverse charge applies",
        "labels": {"bill_to": "Customer", "vat": "Customer VAT ID", "seller_vat": "VAT ID", "invoice_number": "Invoice #",
                   "invoice_date": "Date of issue", "due_date": "Due on", "order_id": "Order reference",
                   "payment_terms": "Payment", "net_total": "Net amount", "tax_total": "Tax amount",
                   "gross_total": "Amount due"},
        "columns": [("description", "Description", 50, "l"), ("qty", "Qty", 300, "r"),
                    ("unit_price", "Unit", 380, "r"), ("net", "Total", 460, "r"),
                    ("tax_rate", "Tax", 530, "r")],
    },
    "D": {
        "font": ("Courier", "Courier-Bold"), "title": None, "seller": ("l", 50),
        "customer_x": 330, "meta": ("columns", 50, 150), "date_fmt": "iso", "thousands": True,
        "rate_fmt": "{:.1f}%", "terms_fmt": "{d} days net",
        "reverse_note": "Reverse charge",
        "labels": {"bill_to": "Recipient", "vat": "VAT reg.", "seller_vat": "VAT reg.", "invoice_number": "Document no.",
                   "invoice_date": "Issued", "due_date": "Pay by", "order_id": "PO / order",
                   "payment_terms": "Conditions", "net_total": "Total net", "tax_total": "Total tax",
                   "gross_total": "Total gross"},
        "columns": [("pos", "No.", 50, "l"), ("product_id", "Code", 80, "l"),
                    ("description", "Item", 130, "l"), ("unit_price", "Price", 390, "r"),
                    ("qty", "Qty", 430, "r"), ("net", "Net", 490, "r"), ("tax_rate", "Tax", 550, "r")],
    },
}


def render_pdf(inv: dict, path: Path, template: str) -> None:
    cfg = TEMPLATES[template]
    labels = cfg["labels"]
    font, font_bold = cfg["font"]
    omit = inv["omit"]
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4

    def put(x, y, s, size=10, bold=False, align="l", max_width=None):
        face = font_bold if bold else font
        if max_width:  # shrink the text so that it never runs off the page
            while size > 5 and c.stringWidth(s, face, size) > max_width:
                size -= 0.5
        c.setFont(face, size)
        {"l": c.drawString, "r": c.drawRightString, "c": c.drawCentredString}[align](x, y, s)

    def money_text(value):
        return f"{value:,.2f}" if cfg["thousands"] else f"{value:.2f}"

    def date_text(d):
        return d.isoformat() if cfg["date_fmt"] == "iso" else d.strftime("%d.%m.%Y")

    top = height - 50
    if cfg["title"]:
        put(50, top, cfg["title"], 22, bold=True)

    align, sx = cfg["seller"]
    put(sx, top, SELLER["name"], 13, bold=True, align=align)
    put(sx, top - 14, SELLER["address"], align=align)
    put(sx, top - 27, f"{labels['seller_vat']}: {SELLER['vat_id']}", align=align)

    # customer block
    customer = inv["customer"]
    cx, y = cfg["customer_x"], top - 75
    put(cx, y, labels["bill_to"], bold=True)
    y -= 14
    room = width - 45 - cx
    put(cx, y, customer["name"], max_width=room)
    if "customer_address" not in omit:
        y -= 13
        put(cx, y, customer["address"], max_width=room)
    if "customer_vat_id" not in omit:
        y -= 13
        put(cx, y, f"{labels['vat']}: {customer['vat_id']}", max_width=room)
    customer_bottom = y

    # meta block
    items = []
    if "invoice_number" not in omit:
        items.append((labels["invoice_number"], inv["invoice_number"]))
    if "invoice_date" not in omit:
        items.append((labels["invoice_date"], date_text(inv["invoice_date"])))
    items.append((labels["due_date"], date_text(inv["due_date"])))
    if "order_id" not in omit:
        items.append((labels["order_id"], inv["order_id"]))
    if "payment_terms" not in omit:
        items.append((labels["payment_terms"], cfg["terms_fmt"].format(d=inv["payment_terms_days"])))

    meta = cfg["meta"]
    my = top - 75
    if meta[0] == "inline":
        for label, value in items:
            put(meta[1], my, f"{label}: {value}", bold=(label == labels["invoice_number"]))
            my -= 13
    else:
        # columns layout: left blocks sit side by side with the customer block; "columns" with
        # x=50 (templates B, D) is placed below/next to the customer block, so start lower for B
        if meta[1] == 50 and cfg["customer_x"] == 50:
            my = customer_bottom - 25
        for label, value in items:
            put(meta[1], my, label, bold=True)
            put(meta[2], my, value)
            my -= 13
    meta_bottom = my

    # table
    y_table = min(customer_bottom, meta_bottom) - 35
    for key, header, x, al in cfg["columns"]:
        put(x, y_table, header, bold=True, align=al)
    c.line(50, y_table - 4, width - 50, y_table - 4)
    row = y_table - 20
    for line in inv["lines"]:
        values = {
            "pos": str(line["position"]), "product_id": line["product_id"],
            "description": line["description"], "qty": str(line["quantity"]),
            "unit_price": money_text(line["unit_price"]),
            "tax_rate": cfg["rate_fmt"].format(line["tax_rate"] * 100),
            "net": money_text(line["net"]),
        }
        for key, header, x, al in cfg["columns"]:
            put(x, row, values[key], align=al)
        row -= 16

    # totals
    row -= 18
    put(380, row, f"{labels['net_total']}:")
    put(545, row, f"{money_text(inv['net'])} EUR", align="r")
    put(380, row - 14, f"{labels['tax_total']}:")
    put(545, row - 14, f"{money_text(inv['tax'])} EUR", align="r")
    put(380, row - 28, f"{labels['gross_total']}:", bold=True)
    put(545, row - 28, f"{money_text(inv['gross'])} EUR", bold=True, align="r")
    if inv["note_reverse"]:
        put(50, row - 28, cfg["reverse_note"])
    c.save()


# ---------------------------------------------------------------- truth files

def _printed(shown: dict) -> dict:
    omit = shown["omit"]
    customer = shown["customer"]
    return {
        "customer_name": customer["name"],
        "customer_address": None if "customer_address" in omit else customer["address"],
        "customer_vat_id": None if "customer_vat_id" in omit else customer["vat_id"],
        "invoice_number": None if "invoice_number" in omit else shown["invoice_number"],
        "invoice_date": None if "invoice_date" in omit else shown["invoice_date"].isoformat(),
        "due_date": shown["due_date"].isoformat(),
        "payment_terms_days": None if "payment_terms" in omit else shown["payment_terms_days"],
        "order_id": None if "order_id" in omit else shown["order_id"],
        "net": float(shown["net"]), "tax": float(shown["tax"]), "gross": float(shown["gross"]),
        "reverse_charge_note": bool(shown["note_reverse"]),
        "lines": [{"position": l["position"], "product_id": l["product_id"],
                   "quantity": l["quantity"], "unit_price": float(l["unit_price"]),
                   "tax_rate": float(l["tax_rate"]), "net": float(l["net"])}
                  for l in shown["lines"]],
    }


def _correct(correct: dict) -> dict:
    customer = correct["customer"]
    return {
        "customer_name": customer["name"], "customer_address": customer["address"],
        "customer_vat_id": customer["vat_id"], "invoice_number": correct["invoice_number"],
        "invoice_date": correct["invoice_date"].isoformat(), "due_date": correct["due_date"].isoformat(),
        "payment_terms_days": correct["payment_terms_days"], "order_id": correct["order_id"],
        "net": float(correct["net"]), "tax": float(correct["tax"]), "gross": float(correct["gross"]),
        "lines": [{"position": l["position"], "product_id": l["product_id"],
                   "quantity": l["quantity"], "unit_price": float(l["unit_price"]),
                   "net": float(l["net"])} for l in correct["lines"]],
    }


def recommendation(error_types: set) -> str:
    if not error_types:
        return "ready_to_send"
    if error_types <= NEEDS_CORRECTION:
        return "needs_correction"
    return "needs_human_review"


def write_truth(path, invoice_id, template, correct, shown, errors, level):
    types = {e["type"] for e in errors}
    truth = {
        "invoice_id": invoice_id, "template": template, "order_id": correct["order_id"],
        "contract_id": correct["contract_id"],
        "fields": _correct(correct), "printed": _printed(shown),
        "errors": errors, "reasoning_level": level,
        "expected_recommendation": recommendation(types),
    }
    Path(path).write_text(json.dumps(truth, indent=2, ensure_ascii=False), encoding="utf-8")
    return truth


# ---------------------------------------------------------------- batch plan

# (level, error types). An empty list means an error-free invoice.
PLAN = (
    [(1, [])] * 12 +
    [(1, ["E1"])] * 2 + [(1, ["E2"])] * 2 + [(1, ["E3"])] * 2 + [(1, ["E4"])] * 2 +
    [(1, ["E5"])] * 2 + [(1, ["E6"])] * 1 + [(1, ["E7"])] * 2 +
    [(2, [])] * 10 + [(2, ["E8"])] * 4 + [(2, ["E9"])] * 3 + [(2, ["E10"])] * 3 +
    [(3, [])] * 7 + [(3, ["E11"])] * 4 + [(3, ["E11", "E9"])] * 2 + [(3, ["E11", "E10"])] * 2
)


def generate_batch(invoices_dir=INVOICES, truth_dir=TRUTH, seed=SEED):
    rng = random.Random(seed)
    customers = load_by_id("customers.json", "customer_id")
    products = load_by_id("products.json", "product_id")
    orders = load_by_id("orders.json", "order_id")
    contracts = load_by_id("contracts.json", "customer_id")
    invoices_dir, truth_dir = Path(invoices_dir), Path(truth_dir)
    invoices_dir.mkdir(parents=True, exist_ok=True)
    truth_dir.mkdir(parents=True, exist_ok=True)
    for old in list(invoices_dir.glob("INV-*.pdf")) + list(truth_dir.glob("INV-*.json")):
        old.unlink()

    # features of every order, used to pick suitable orders for each case
    features = {}
    for oid, order in orders.items():
        customer = customers[order["customer_id"]]
        inv = build_invoice(order, customer, contracts[customer["customer_id"]], products, "X", START_DATE)
        features[oid] = {
            "reverse": customer["tax_status"] == "reverse_charge",
            "adjusted": any(l["unit_price"] != l["list_price"] for l in inv["lines"]),
        }
    unused = sorted(orders)

    def take(predicate, label):
        pool = [o for o in unused if predicate(features[o])]
        if not pool:
            raise RuntimeError(f"No unused order available for: {label}")
        chosen = rng.choice(pool)
        unused.remove(chosen)
        return chosen

    def predicate_for(level, types):
        if not types and level == 1:
            return lambda f: not f["reverse"] and not f["adjusted"]
        if not types and level == 2:
            return lambda f: f["reverse"] or f["adjusted"]
        if not types and level == 3:
            return lambda f: f["reverse"] and f["adjusted"]
        if "E4" in types:
            return lambda f: not f["reverse"]
        if "E10" in types:
            return lambda f: f["reverse"]
        if "E9" in types:
            return lambda f: f["adjusted"]
        return lambda f: True

    # allocate orders to the most demanding cases first
    demand = sorted(range(len(PLAN)), key=lambda i: (
        0 if (PLAN[i][0] == 3 and not PLAN[i][1]) else
        1 if ("E9" in PLAN[i][1]) else
        2 if ("E10" in PLAN[i][1]) else
        3 if (PLAN[i][0] == 2 and not PLAN[i][1]) else 4))
    assigned = {}
    for i in demand:
        level, types = PLAN[i]
        if types == ["E7"]:
            continue
        assigned[i] = take(predicate_for(level, types), f"level {level} {types}")

    # build the sequence: shuffle normal invoices, then place duplicates after their originals
    normal = [i for i in range(len(PLAN)) if PLAN[i][1] != ["E7"]]
    rng.shuffle(normal)
    sequence = [("case", i) for i in normal]
    originals = [i for i in normal if PLAN[i] == (1, [])]
    rng.shuffle(originals)
    dup_count = sum(1 for p in PLAN if p[1] == ["E7"])
    for original in originals[:dup_count]:
        position = sequence.index(("case", original))
        sequence.insert(rng.randint(position + 1, len(sequence)), ("dup", original))

    template_names = sorted(TEMPLATES)
    template_offset = rng.randint(0, len(template_names) - 1)
    ids_by_case = {}
    results = []
    for index, (kind, case) in enumerate(sequence):
        invoice_number = f"INV-2026-{index + 1:03d}"
        invoice_date = START_DATE + timedelta(days=int(index * 0.8))
        template = template_names[(index + template_offset) % len(template_names)]

        if kind == "dup":
            order = orders[assigned[case]]
            customer = customers[order["customer_id"]]
            correct = build_invoice(order, customer, contracts[customer["customer_id"]], products,
                                    invoice_number, invoice_date)
            shown = copy.deepcopy(correct)
            errors = [{"type": "E7", "original_invoice_id": ids_by_case[case],
                       "lookup_chain": ["log of processed invoices -> same order, items and amounts"]}]
            level = 1
        else:
            level, types = PLAN[case]
            order = orders[assigned[case]]
            customer = customers[order["customer_id"]]
            contract = contracts[customer["customer_id"]]
            correct = build_invoice(order, customer, contract, products, invoice_number, invoice_date)
            shown = copy.deepcopy(correct)
            errors = []
            if "E8" in types:
                other = rng.choice([c for c in customers.values() if c["customer_id"] != customer["customer_id"]])
                shown = build_invoice(order, other, contracts[other["customer_id"]], products,
                                      invoice_number, invoice_date)
                errors.append({"type": "E8", "order_id": order["order_id"],
                               "expected_customer": customer["name"], "found_customer": other["name"],
                               "lookup_chain": [f"invoice order {order['order_id']} -> order record",
                                                f"order customer {customer['customer_id']}",
                                                "compare with invoiced customer"]})
            for error_type in types:
                if error_type in INJECTORS:
                    errors.append(INJECTORS[error_type](shown, correct, rng, None))
            if errors:
                level = max(ERROR_LEVEL[e["type"]] for e in errors)
            ids_by_case[case] = invoice_number

        render_pdf(shown, invoices_dir / f"{invoice_number}.pdf", template)
        results.append(write_truth(truth_dir / f"{invoice_number}.json", invoice_number,
                                   template, correct, shown, errors, level))
    return results


def main():
    results = generate_batch()
    by_level = {1: 0, 2: 0, 3: 0}
    clean = 0
    for r in results:
        by_level[r["reasoning_level"]] += 1
        clean += not r["errors"]
    print(f"Created {len(results)} invoices in {INVOICES}")
    print(f"  level 1: {by_level[1]}, level 2: {by_level[2]}, level 3: {by_level[3]}")
    print(f"  error-free: {clean}, with errors: {len(results) - clean}")


if __name__ == "__main__":
    main()