"""Regenerate ecommerce_orders_messy.csv deterministically: python make_ecommerce_orders_messy.py

A believable Indian D2C order export with the problems BOBI must catch:
spacing and capitalisation variants in labels, two exact duplicate rows, blank discounts,
a dozen revenue values exported in paise (x100), one order dated in the future,
and Cancelled / Returned rows that should not count as revenue.
"""

import csv
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

OUT = Path(__file__).with_name("ecommerce_orders_messy.csv")
ROWS = 2424  # plus one future-dated order and two duplicated rows = 2,427

PRODUCTS = [
    ("Nimbus Office Chair", "Furniture", 8999),
    ("Aurora Desk Lamp", "Furniture", 1999),
    ("Halo Smart Speaker", "Electronics", 4999),
    ("Pulse Wireless Buds", "Electronics", 2999),
    ("Zephyr Running Shoe", "Footwear", 3999),
    ("Ridge Hiking Backpack", "Outdoor", 3499),
    ("Mica Coffee Grinder", "Kitchen", 2499),
    ("Drift Linen Shirt", "Apparel", 1499),
]
CHANNELS = [("Paid Search", 34), ("Organic", 28), ("Instagram", 22), ("Email", 16)]
CITIES = ["Mumbai", "Bengaluru", "Delhi", "Pune", "Hyderabad", "Chennai", "Kolkata", "Ahmedabad"]
STATUSES = [("Delivered", 84), ("Shipped", 7), ("Cancelled", 5), ("Returned", 4)]
DISCOUNTS = [0, 0, 0, 5, 10, 15, 20]


def money(value):
    return str(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def weighted(rng, pairs):
    return rng.choices([p for p, _ in pairs], weights=[w for _, w in pairs])[0]


def main():
    rng = random.Random(20261128)
    start = date(2024, 10, 1)
    span = (date(2026, 10, 31) - start).days
    customers = [f"cust{n:04d}@mail.in" for n in range(1, 841)]
    rows = []
    for i in range(ROWS):
        # Gentle growth: later days are a little more likely.
        day = start + timedelta(days=int(span * (rng.random() ** 0.85)))
        name, category, price = rng.choice(PRODUCTS)
        quantity = rng.choices([1, 2, 3, 4], weights=[62, 25, 9, 4])[0]
        discount = rng.choice(DISCOUNTS)
        revenue = Decimal(quantity * price) * (Decimal(100 - discount) / 100)
        rows.append(
            {
                "order_id": f"ORD{1000 + i}",
                "order_date": day.isoformat(),
                "customer_email": rng.choice(customers[: 300]) if rng.random() < 0.55 else rng.choice(customers),
                "product_name": name,
                "category": category,
                "channel": weighted(rng, CHANNELS),
                "city": rng.choice(CITIES),
                "quantity": str(quantity),
                "unit_price": str(price),
                "discount_pct": str(discount),
                "revenue": money(revenue),
                "status": weighted(rng, STATUSES),
            }
        )
    rows.sort(key=lambda r: (r["order_date"], r["order_id"]))
    for i, row in enumerate(rows):
        row["order_id"] = f"ORD{1000 + i}"

    # Messy, on purpose.
    picks = rng.sample(range(len(rows)), 60)
    for n, i in enumerate(picks[:7]):
        rows[i]["channel"] = f" {rows[i]['channel']} " if n % 2 else f"{rows[i]['channel']}  "
    for i in picks[7:37]:
        rows[i]["city"] = rows[i]["city"] + " "
    variants = {"Paid Search": ["Paid  Search", "paid search"], "Organic": ["organic"], "Instagram": ["INSTAGRAM"]}
    for n, i in enumerate(picks[37:60]):
        if rows[i]["channel"].strip() in variants:
            options = variants[rows[i]["channel"].strip()]
            rows[i]["channel"] = options[n % len(options)]
    for i in rng.sample(range(len(rows)), 41):
        rows[i]["discount_pct"] = ""
    for i in rng.sample(range(len(rows)), 12):
        rows[i]["revenue"] = str(int(Decimal(rows[i]["revenue"]) * 100))
    future = dict(rows[-1], order_id=f"ORD{1000 + len(rows)}", order_date="2027-03-14")
    rows.append(future)
    for i in (5, 911):
        rows.insert(i + 1, dict(rows[i]))

    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {OUT.name}")


if __name__ == "__main__":
    main()
