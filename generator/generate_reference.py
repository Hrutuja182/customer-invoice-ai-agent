"""Create the artificial master data: customers, products (price list), contracts, orders.

Run from the project root:  python generator/generate_reference.py
The seed is fixed, so the same data is created every time.
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

SEED = 42
ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "data" / "reference"

random.seed(SEED)
Faker.seed(SEED)

# (country code, Faker locale, tax status). The first group is domestic (German VAT applies).
DOMESTIC = [("DE", "de_DE", "domestic")] * 14
EU_OTHER = [
    ("SE", "sv_SE", "reverse_charge"),
    ("FR", "fr_FR", "reverse_charge"),
    ("NL", "nl_NL", "reverse_charge"),
    ("AT", "de_AT", "reverse_charge"),
    ("IT", "it_IT", "reverse_charge"),
    ("ES", "es_ES", "reverse_charge"),
]

PRODUCT_NAMES = [
    "Hex bolt M8 (100 pcs)", "Hex bolt M10 (100 pcs)", "Steel washer M8 (100 pcs)",
    "Steel washer M10 (100 pcs)", "Lock nut M8 (100 pcs)", "Cable ties (500 pcs)",
    "Safety gloves (pair)", "Safety goggles", "Ear protection", "Hard hat",
    "Technical manual", "Maintenance handbook", "Safety guide", "Hydraulic hose 2 m",
    "Hydraulic fitting", "Bearing 6204", "Bearing 6205", "Drive belt B50",
    "Lubricant 1 l", "Lubricant 5 l", "Cutting disc 125 mm", "Drill bit set",
    "Welding wire 1 kg", "Sealant cartridge", "Pipe clamp 32 mm", "Pipe clamp 50 mm",
    "Pressure gauge", "Valve DN15", "Valve DN25", "Spare parts kit",
]
LOW_TAX = {"Technical manual", "Maintenance handbook", "Safety guide"}  # 7% rate


def latin1_safe(text: str) -> bool:
    try:
        text.encode("latin-1")
        return True
    except UnicodeEncodeError:
        return False


def make_customers():
    customers = []
    pool = DOMESTIC + EU_OTHER
    for index, (country, locale, tax_status) in enumerate(pool, start=1):
        fake = Faker(locale)
        Faker.seed(SEED + index)
        while True:
            name = fake.company()
            address = f"{fake.street_address()}, {fake.postcode()} {fake.city()}, {country}"
            if latin1_safe(name) and latin1_safe(address) and "\n" not in address:
                break
        digits = "".join(random.choice("0123456789") for _ in range(9))
        customers.append({
            "customer_id": f"C{index:03d}",
            "name": name,
            "address": address,
            "country": country,
            "vat_id": f"{country}{digits}",
            "tax_status": tax_status,
        })
    return customers


def make_products():
    products = []
    for index, name in enumerate(PRODUCT_NAMES, start=1):
        price = round(random.uniform(3, 150) * 2) / 2  # steps of 0.50
        products.append({
            "product_id": f"P{index:03d}",
            "name": name,
            "unit_price": float(price),
            "tax_rate": 0.07 if name in LOW_TAX else 0.19,
        })
    return products


def make_contracts(customers, products):
    contracts = []
    for index, customer in enumerate(customers, start=1):
        special = {}
        if random.random() < 0.35:  # some customers have a fixed contract price on 1-2 products
            for product in random.sample(products, k=random.choice([1, 2])):
                special[product["product_id"]] = round(product["unit_price"] * random.choice([0.8, 0.85, 0.9]), 2)
        contracts.append({
            "contract_id": f"K{index:03d}",
            "customer_id": customer["customer_id"],
            "discount_percent": random.choice([0, 0, 5, 10]),
            "payment_terms_days": random.choice([14, 30, 30, 45, 60]),
            "valid_from": "2026-01-01",
            "valid_until": "2026-12-31",
            "special_prices": special,
        })
    return contracts


def make_orders(customers, products):
    orders = []
    number = 1
    for customer in customers:
        for _ in range(random.choice([2, 3, 4])):
            lines = []
            for product in random.sample(products, k=random.choice([1, 2, 3, 4])):
                lines.append({"product_id": product["product_id"], "quantity": random.choice([5, 10, 20, 25, 40, 50, 100])})
            orders.append({
                "order_id": f"O{number:03d}",
                "customer_id": customer["customer_id"],
                "order_date": (date(2026, 7, 1) + timedelta(days=random.randint(0, 120))).isoformat(),
                "lines": lines,
            })
            number += 1
    random.shuffle(orders)
    for new_number, order in enumerate(orders, start=1):  # renumber after shuffle
        order["order_id"] = f"O{new_number:03d}"
    return orders


def write(name, data):
    (REF / name).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def main():
    REF.mkdir(parents=True, exist_ok=True)
    customers = make_customers()
    products = make_products()
    contracts = make_contracts(customers, products)
    orders = make_orders(customers, products)
    write("customers.json", customers)
    write("products.json", products)
    write("contracts.json", contracts)
    write("orders.json", orders)
    print(f"{len(customers)} customers, {len(products)} products, {len(contracts)} contracts, {len(orders)} orders")


if __name__ == "__main__":
    main()