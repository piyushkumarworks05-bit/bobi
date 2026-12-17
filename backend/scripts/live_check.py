#!/usr/bin/env python3
"""One-command check of the AI-backed features with YOUR real key.

    export ANALYST_PROVIDER=gemini   GEMINI_API_KEY=...        # or:
    export ANALYST_PROVIDER=openai   OPENAI_API_KEY=...  OPENAI_MODEL=...  [OPENAI_BASE_URL=...]
    python scripts/live_check.py

It builds a small made-up shop (no real data), then checks, in a throw-away data folder:
  1. the briefing over two linked tables is VERIFIED and finds the planted cause (no AI needed);
  2. the AI-written summary: at least one paragraph passes the number check;
  3. a free-form question: plan -> approve -> SQL -> independent verification.
The only things sent to the provider are made-up figures. The key is never printed or stored.
Use --selftest to run the same script against a scripted fake provider (no key, no network).
Exit code 0 = everything passed; 1 = something failed.
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from analyst_engine.analysis import FakeProvider  # noqa: E402
from analyst_engine.api import create_app  # noqa: E402

H = {"X-Review-Intent": "local-review"}
SEGMENT = {1: "Retail", 2: "Retail", 3: "Retail", 4: "Wholesale", 5: "Wholesale", 6: "Wholesale"}
REGIONS = ["North", "South", "East", "West"]
results = []


def orders():
    rows, n = ["order_id,order_date,customer_id,region,qty,amount"], 0
    for month in (1, 2, 3):
        for day in range(1, 29):
            for cust in range(1, 7):
                n += 1
                amount = 100 * (0.5 if month == 3 and SEGMENT[cust] == "Wholesale" else 1)
                rows.append(
                    f"{n},2026-{month:02d}-{day:02d},{cust},{REGIONS[n % 4]},{1 + n % 3},{amount}"
                )
    return ("\n".join(rows) + "\n").encode()


def customers():
    rows = ["customer_id,customer_name,segment"] + [
        f"{c},Customer {c},{s}" for c, s in SEGMENT.items()
    ]
    return ("\n".join(rows) + "\n").encode()


def step(name, fn):
    try:
        status, detail = fn()
    except Exception as exc:  # noqa: BLE001 - a check script must report, not crash
        status, detail = "FAIL", f"{type(exc).__name__}: {str(exc)[:300]}"
        if os.getenv("LIVE_CHECK_TRACE"):
            traceback.print_exc()
    results.append((name, status, detail))
    print(f"[{status}] {name}: {detail}", flush=True)
    return status


def main():
    selftest = "--selftest" in sys.argv
    if not selftest:
        choice = os.getenv("ANALYST_PROVIDER", "gemini").strip().lower()
        need = "OPENAI_API_KEY" if choice.startswith("openai") else "GEMINI_API_KEY"
        if not os.getenv(need):
            print(f"Set {need} (and ANALYST_PROVIDER if not gemini) first, or use --selftest.")
            return 2
        print(f"Provider: {choice}; made-up data only; key is not printed.", flush=True)
    with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(tmp)) as client:
        logging.getLogger("analyst.access").setLevel(logging.CRITICAL)  # keep the output readable
        ctx = {}

        def upload(name, data):
            r = client.post(
                "/api/import",
                headers=H,
                files={"file": (name, data, "text/csv")},
                data={"options": '{"header":true}'},
            )
            assert r.status_code == 200, r.text
            return r.json()["datasets"][0]["dataset_id"]

        def setup():
            ds = {
                "orders": upload("orders.csv", orders()),
                "customers": upload("customers.csv", customers()),
            }
            p = client.post(
                "/api/analysis/projects",
                headers=H,
                json={"name": "Live check", "tables": ds, "actor": "Check"},
            ).json()["id"]
            s = client.get(f"/api/analysis/projects/{p}/briefing/setup").json()
            t = next(t for t in s["tables"] if t["table"] == "orders")
            link = next(x for x in s["link_suggestions"] if x["table"] == "orders")
            seg = next(d for d in link["dimensions"] if d["name"] == "segment")
            mapping = {
                **{k: v for k, v in t["suggested"].items() if k != "dimensions"},
                "table": "orders",
                "measure_kind": "money",
                "dimensions": [seg["id"]],
                "links": [
                    {
                        "right_table": "customers",
                        "left_key": link["left_key"],
                        "right_key": link["right_key"],
                        "columns": [seg["column"]],
                    }
                ],
            }
            r = client.post(
                f"/api/analysis/projects/{p}/briefing/confirm",
                headers=H,
                json={
                    "actor": "Check",
                    "confirmed": True,
                    "approve_versions": True,
                    "context": {"currency": "₹"},
                    "mapping": mapping,
                },
            )
            assert r.status_code == 200, r.text
            ctx.update(project=p, tables=ds)
            b = client.post(
                f"/api/analysis/projects/{p}/briefing/run", headers=H, json={"actor": "Check"}
            ).json()
            ctx["briefing"] = b
            assert b["verification"]["status"] == "VERIFIED", b["verification"]
            text = " ".join(f["text"] for f in b["findings"])
            assert "Wholesale" in text, "the planted cause was not found"
            return (
                "PASS",
                f"VERIFIED, {len(b['verification'].get('checks', []))} checks, found Wholesale",
            )

        def summary():
            b, p = ctx["briefing"], ctx["project"]
            if selftest:
                f = next(f for f in b["findings"] if "Wholesale" in f["text"])
                client.app.state.analysis_provider_factory = lambda: FakeProvider(
                    [{"paragraphs": [{"text": f["text"], "cites": [f["id"]]}]}]
                )
            r = client.post(
                f"/api/analysis/projects/{p}/briefing/narrative", headers=H, json={"actor": "Check"}
            )
            assert r.status_code == 200, r.text
            n = r.json()["narrative"]
            kept, withheld = len(n["paragraphs"]), len(n["withheld"])
            if kept == 0:
                reasons = "; ".join(w["reason"] for w in n["withheld"]) or "no paragraphs returned"
                return (
                    "FAIL",
                    f"all paragraphs withheld ({reasons}). The model broke the rules; try a stronger model.",
                )
            first = n["paragraphs"][0]["text"][:140]
            status = "PASS" if not withheld else "WARN"
            return status, f"{kept} kept, {withheld} withheld. First: {first}"

        def question():
            p = ctx["project"]
            for ds in ctx[
                "tables"
            ].values():  # the automated data checks, as a person would run them
                client.post(f"/api/datasets/{ds}/checks", headers=H, json={"config": {}})
            client.post(
                f"/api/analysis/projects/{p}/quick-start/apply",
                headers=H,
                json={"actor": "Check", "confirmed": True, "approve_versions": True},
            )
            if selftest:
                defs = client.get(f"/api/analysis/projects/{p}/definitions").json()["metrics"]
                metric = next(
                    d
                    for d in defs
                    if d["spec"]["name"].startswith("Total amount")
                    and "orders" in d["spec"]["name"]
                )
                prof = client.get(f"/api/datasets/{ctx['tables']['orders']}/profile").json()
                col = next(c["id"] for c in prof["columns"] if c["name"] == "region")
                plan = {
                    "status": "ready",
                    "metric_id": metric["id"],
                    "tables": ["orders"],
                    "group_by": [f"orders.{col}"],
                    "interpretation": "Total amount by region.",
                }
                client.app.state.analysis_provider_factory = lambda: FakeProvider([plan])
            q = client.post(
                f"/api/analysis/projects/{p}/ask",
                headers=H,
                json={"question": "What is the total amount by region?", "actor": "Check"},
            )
            assert q.status_code == 200, q.text
            q = q.json()
            assert q["status"] == "awaiting_plan_approval", (
                f"plan not produced: {q.get('status')} {q.get('message', '')}"
            )
            if selftest:
                fake = FakeProvider(
                    [
                        {"language": "sql", "code": q["canonical_sql"]},
                        {
                            "claims": [
                                {
                                    "label": "FACT",
                                    "text": "The returned group total is {{result.0.value}}.",
                                    "references": ["result.0.value"],
                                }
                            ]
                        },
                    ]
                )
                client.app.state.analysis_provider_factory = lambda: fake
            r = client.post(
                f"/api/analysis/questions/{q['id']}/execute",
                headers=H,
                json={"actor": "Check", "confirmed": True},
            )
            assert r.status_code == 200, r.text
            r = r.json()
            assert r["status"] in ("verified", "preliminary"), f"status {r['status']}"
            assert len(r["result"]) == 4, f"expected 4 regions, got {len(r['result'])}"
            why = ""
            if r["status"] != "verified":
                prelim = r.get("preliminary")
                prelim = prelim if isinstance(prelim, list) else [prelim] if prelim else []
                weak = [
                    f"{c['check']}={c['status']}"
                    for c in r.get("verification", [])
                    if c["status"] not in ("PASS", "NOT_APPLICABLE")
                ]
                why = " Why: " + "; ".join(str(x)[:160] for x in [*prelim, *weak][:4])
            return (
                "PASS" if r["status"] == "verified" else "WARN"
            ), f"status {r['status']}, 4 regions.{why}"

        if step("Briefing over two linked tables (no AI)", setup) == "PASS":
            step("AI-written summary passes the number check", summary)
            step("Free-form question: plan, approve, run, verify", question)
    bad = [r for r in results if r[1] == "FAIL"]
    print(
        "\nRESULT:",
        "all passed"
        if not bad and all(r[1] == "PASS" for r in results)
        else ("passed with warnings" if not bad else f"{len(bad)} failed"),
    )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
