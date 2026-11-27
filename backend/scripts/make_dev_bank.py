"""Synthetic development fixtures, independent of any private grading material."""

import csv
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "tests" / "dev_bank"
REF = date(2032, 7, 20)


def issue(check, column, kind=None, rows=None):
    return {"check": check, "column": column, "kind": kind, "row_numbers": rows or []}


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    cases = []

    def write(name, rows, issues, config=None, hostile=False):
        if name.endswith(".json"):
            (ROOT / name).write_text(json.dumps(rows, indent=2))
        else:
            with (ROOT / name).open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
        cases.append(
            {
                "file": name,
                "issues": issues,
                "config": {"reference_date": REF.isoformat(), **(config or {})},
                "hostile": hostile,
            }
        )

    rows = []
    for i in range(8):
        rows.append(
            {
                "event_id": f"Z{i}",
                "amount": 71 + i if i < 7 else 4300,
                "small_amount": 21 + i if i < 7 else ".05",
                "quantity": -2 if i == 6 else 2,
                "price": 0 if i == 5 else 18,
                "percent": 145 if i == 4 else 8,
                "event_date": (
                    REF + timedelta(days=800 if i == 7 else -5000 if i == 6 else -i)
                ).isoformat(),
                "rebate": "" if i >= 6 else 0,
            }
        )
    write(
        "odd_values.csv",
        rows,
        [
            issue("outliers", "amount", "extreme_single_value", [8]),
            issue("outliers", "small_amount", "unusually_small_values", [8]),
            issue("outliers", "percent", "many_moderately_high_values", [5]),
            issue("range_plausibility", "quantity", "negative", [7]),
            issue("range_plausibility", "price", "zero_price", [6]),
            issue("range_plausibility", "percent", "percentage_range", [5]),
            issue("range_plausibility", "event_date", "future", [8]),
            issue("range_plausibility", "event_date", "past", [7]),
            issue("missing_values", "rebate", "null_or_blank", [7, 8]),
        ],
    )
    rows = [
        {"sample_id": f"S{i}", "amount": v}
        for i, v in enumerate(list(range(31, 43)) + [3100, 3300, 3500])
    ]
    write(
        "scaled_readings.csv",
        rows,
        [
            issue("unit_scale", "amount", rows=[13, 14, 15]),
            issue("outliers", "amount", "extreme_high_group", [13, 14, 15]),
        ],
    )
    rows = [
        {"sample_id": f"F{i}", "arrival_date": d, "charge": v, "currency": c}
        for i, (d, v, c) in enumerate(
            [
                ("04/07/2032", "1,234.50", "USD"),
                ("2032-07-05", "1.234,50", "EUR"),
                ("18/07/2032", "1234.50", "USD"),
                ("2032-07-08", " 1234.50 ", "EUR"),
                ("06/07/2032", "$1,234.50", "USD"),
                ("2032-07-09", "€1.234,50", "EUR"),
            ]
        )
    ]
    write(
        "format_samples.csv",
        rows,
        [
            issue("mixed_formats", "arrival_date", "dates"),
            issue("mixed_formats", "charge", "numeric_text"),
            issue("mixed_formats", "charge", "currencies"),
            issue("mixed_formats", "currency", "currencies"),
        ],
    )
    rows = [
        {
            "event_id": "M1",
            "account_id": "a",
            "amount": 51,
            "event_at": "2032-07-20T09:00:00Z",
            "status": "failed",
        },
        {
            "event_id": "M2",
            "account_id": "a",
            "amount": 51,
            "event_at": "2032-07-20T09:03:00Z",
            "status": "SUCCEEDED",
        },
        {
            "event_id": "M3",
            "account_id": "b",
            "amount": 67,
            "event_at": "2032-07-20T10:00:00Z",
            "status": "succeeded",
        },
        {
            "event_id": "M4",
            "account_id": "c",
            "amount": 73,
            "event_at": "2032-07-20T11:00:00Z",
            "status": "succeeded",
        },
        {
            "event_id": "M5",
            "account_id": "d",
            "amount": 81,
            "event_at": "2032-07-20T12:00:00Z",
            "status": "succeeded",
        },
    ]
    rows.append(dict(rows[-1]))
    write(
        "event_retries.csv",
        rows,
        [
            issue("duplicates", "event_id", "exact", [5, 6]),
            issue("duplicates", "account_id", "near", [1, 2]),
            issue("category_variants", "status", "similar_labels", [2, 3, 4, 5, 6]),
        ],
        {"near_keys": ["c0002", "c0003"], "near_time_column": "c0004"},
    )
    rows = [
        {"item_id": f"C{i}", "status": s, "place": p, "team": t}
        for i, (s, p, t) in enumerate(
            [
                ("approved", "River Market", "Engineering"),
                ("APPROVED", "RiverMarket", "Eng"),
                (" approved ", "River Market", "Engineering"),
                ("aproved", "RiverMarket", "Engineering"),
            ]
        )
    ]
    write(
        "category_labels.csv",
        rows,
        [issue("category_variants", c, "similar_labels") for c in ("status", "place", "team")],
    )
    rows = []
    for i in range(20):
        rows.append(
            {
                "event_id": f"I{i}",
                "user_id": "regular-a" if i < 12 else "dummy_worker" if i == 12 else f"real-{i}",
                "phone": "7777777777" if i == 13 else str(6523400100 + i),
                "email": "person@example.net" if i == 14 else f"person{i}@acme.co",
                "amount": 17,
                "opt_in": "" if i >= 17 else "no",
            }
        )
    write(
        "internal_missing.csv",
        rows,
        [
            issue("internal_patterns", "user_id", rows=list(range(1, 14))),
            issue("internal_patterns", "phone", rows=[14]),
            issue("internal_patterns", "email", rows=[15]),
            issue("missing_values", "opt_in", "null_or_blank", [18, 19, 20]),
        ],
    )
    rows = [
        {"event_id": f"R{i}", "amount": v, "customer": "test_probe" if i == 11 else f"client-{i}"}
        for i, v in enumerate(list(range(21, 30)) + [2100, 2200, 25])
    ]
    rows.append(dict(rows[0]))
    expected = sum(Decimal(str(r["amount"])) for r in rows) - Decimal(str(rows[0]["amount"]))
    write(
        "reconcile_cases.csv",
        rows,
        [
            issue("unit_scale", "amount", rows=[10, 11]),
            issue("outliers", "amount", "extreme_high_group", [10, 11]),
            issue("duplicates", "event_id", "exact", [1, 13]),
            issue("internal_patterns", "customer", rows=[12]),
            issue("reconciliation", "amount", "supplied_figure"),
        ],
        {
            "known_figures": [
                {
                    "column": "c0002",
                    "expected": str(expected),
                    "interpretation": "All raw amount cells; source owner supplies a total excluding one repeated import",
                }
            ]
        },
    )
    clean = [
        {
            "event_id": f"Q{i}",
            "amount": 95 + i,
            "quantity": 1 + i % 3,
            "price": 5 + i % 6,
            "percent": 5 + i % 10,
            "event_date": (REF - timedelta(days=i)).isoformat(),
            "material": ("oak", "steel", "glass")[i % 3],
        }
        for i in range(24)
    ]
    write("clean_orders.csv", clean, [])
    write(
        "clean_ledger.json",
        [
            {"id": f"J{i}", "amount": 20 + i, "status": ("paid", "pending", "void")[i % 3]}
            for i in range(8)
        ],
        [],
    )
    hostile = []
    weekend = []
    for i in range(35):
        d = REF - timedelta(days=35 - i)
        amount = 300 if d.weekday() >= 5 else 100
        if d.weekday() >= 5:
            weekend.append(i + 1)
        hostile.append({"event_id": f"L{i}", "amount": amount, "event_date": d.isoformat()})
    # Large and tiny real events, on otherwise ordinary weekdays; repeated raw record is genuine.
    hostile[1]["amount"] = 80000
    hostile[2]["amount"] = ".02"
    weekend = [i for i in weekend if i not in (2, 3)]
    hostile.append(dict(hostile[5]))
    write(
        "hostile_legitimate.csv",
        hostile,
        [
            issue("outliers", "amount", "extreme_single_value", [2]),
            issue("outliers", "amount", "unusually_small_values", [3]),
            issue("outliers", "amount", "many_moderately_high_values", weekend),
            issue("duplicates", "event_id", "exact", [6, 36]),
        ],
        hostile=True,
    )
    arithmetic = [
        {
            "quantity": n,
            "unit_price": price,
            "discount": "0.1",
            "total": str(Decimal(n * price) * Decimal("0.9")),
        }
        for n, price in enumerate(range(80, 85), 1)
    ]
    arithmetic[-1]["total"] = str(Decimal(arithmetic[-1]["total"]) + 1)
    write("arithmetic.csv", arithmetic, [issue("arithmetic_consistency", "total", rows=[5])])
    (ROOT / "manifest.json").write_text(
        json.dumps(
            {
                "metric_unit": "One planted question-pattern per check/column; row overlap reported separately.",
                "cases": cases,
            },
            indent=2,
        )
    )
    print(f"Created {len(cases)} independent synthetic development files.")


if __name__ == "__main__":
    main()
