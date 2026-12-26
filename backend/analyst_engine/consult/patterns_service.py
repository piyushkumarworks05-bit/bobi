"""Run seasonality, cohorts and customer groups from the confirmed briefing setup."""

from __future__ import annotations

from ..errors import EngineError
from . import compute, links as linking, patterns, service
from .service import _now, _saved


def _public(r):
    def frac(x, d=2):
        from decimal import Decimal

        return None if x is None else str(round(Decimal(x.numerator) / Decimal(x.denominator), d))

    out = {}
    s = r["seasonal"]
    out["seasonal"] = {"enough": s["enough"], "months": s["months"]}
    if s["enough"]:
        out["seasonal"].update(
            first=s["first"],
            last=s["last"],
            index={patterns.MONTHS[m - 1]: frac(v, 3) for m, v in sorted(s["index"].items())},
            years_above={patterns.MONTHS[m - 1]: s["years_above"][m] for m in s["years_above"]},
            years_seen={patterns.MONTHS[m - 1]: s["years_seen"][m] for m in s["years_seen"]},
            yoy=None
            if "yoy" not in s
            else {
                "label": s["yoy"]["label"],
                "prior_label": s["yoy"]["prior_label"],
                "pct": frac(s["yoy"]["pct"], 1),
            },
        )
    w = r["weekday"]
    out["weekday"] = {"enough": w["enough"]}
    if w["enough"]:
        out["weekday"].update(
            days=w["days"],
            index={patterns.DOW[k]: frac(v, 3) for k, v in sorted(w["index"].items())},
        )
    c = r["cohorts"]
    out["cohorts"] = (
        None
        if c is None
        else {
            "enough": c["enough"],
            "customers": c["customers"],
            "rows": [
                {"cohort": x["label"], "size": x["size"], "again_after_months": x["cells"]}
                for x in c.get("rows", [])
            ],
        }
    )
    g = r["rfm"]
    out["customer_groups"] = (
        None
        if g is None
        else {
            "enough": g["enough"],
            "customers": g["customers"],
            "as_of": None if not g["enough"] else g["as_of"].isoformat(),
            "segments": []
            if not g["enough"]
            else [
                {
                    "segment": x["segment"],
                    "meaning": x["meaning"],
                    "customers": x["customers"],
                    "total": frac(x["total"]),
                    "share_of_customers_pct": frac(x["share_customers"], 1),
                    "share_of_total_pct": frac(x["share_total"], 1),
                }
                for x in g["segments"]
            ],
        }
    )
    return out


def run(engine, project, actor):
    with engine.lock:
        setup = _saved(engine, project, "briefing_setup")
        if not setup:
            raise EngineError("Confirm the business details and column choices first.")
        context, mapping = setup["context"], setup["mapping"]
        p, tables, versions, _, _, _, _, approvals = engine._snapshot(project, True)
        if approvals:
            raise EngineError("A table version needs approval before this can run.")
        dataset = p["tables"][mapping["table"]]
        if versions[dataset] != setup["version"]:
            raise EngineError(
                "The table changed after you confirmed the setup. Review the column choices again."
            )
        if not mapping.get("date"):
            raise EngineError("These patterns need a date column in the setup.")
        rows = tables[mapping["table"]].rows
        if mapping["links"]:
            for alias, saved in setup.get("link_versions", {}).items():
                if versions[p["tables"][alias]] != saved:
                    raise EngineError(
                        f"The linked table '{alias}' changed after you confirmed the setup. Review the links again."
                    )
            rows, _ = linking.apply_links(rows, tables, mapping["links"])
    parsed, left = compute.parse_rows(rows, mapping)
    keys = left.pop("_keys") if mapping.get("customer") else None
    if not parsed:
        raise EngineError("No rows have both a readable amount and date.")
    result = patterns.analyse(parsed, keys)
    checks = patterns.verify(result, parsed, keys)
    ok = all(c["ok"] for c in checks)
    done = patterns.compose(result, context, mapping)
    payload = {
        "generated_at": _now(),
        "generated_by": actor,
        **_public(result),
        "findings": done["findings"] if ok else [],
        "withheld": done["withheld"],
        "verification": {"status": "VERIFIED" if ok else "BLOCKED", "checks": checks},
        "honesty": [
            "Only complete months are used. Customers are counted, never named.",
            "Seasonality describes the past; it is not a forecast.",
            "Rows without a readable amount or date are left out, as in the briefing.",
        ],
        "source": {
            "table": mapping["table"],
            "dataset": dataset,
            "version": versions[dataset],
            "rows_used": len(parsed),
        },
    }
    with engine.lock:
        engine._put("patterns", project, payload, record_id=f"patterns-{project}")
        engine._log(project, "patterns_run", actor, {"status": payload["verification"]["status"]})
    return payload


def latest(engine, project):
    with engine.lock:
        return _saved(engine, project, "patterns") or {"exists": False}


_ = service
