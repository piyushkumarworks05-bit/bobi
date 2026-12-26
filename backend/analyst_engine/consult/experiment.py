"""A/B test readout: is the split healthy, is the difference real, did any guardrail get worse?

Counts and sums are exact; p-values use the functions in ``stats``. A second route recomputes the
counts and sums from SQL and checks the p-values two ways. Health problems (a split that is not as
planned, users in two groups, too few users) are reported first and block a "win" verdict.
"""

from __future__ import annotations

import html
import math
import statistics  # noqa: F401
from collections import Counter, defaultdict
from fractions import Fraction

import duckdb

from ..errors import EngineError
from ..numbers import number as exact_number
from . import stats, words
from .compute import parse_date
from .format import number_text, percent

BINARY = {"1": 1, "0": 0, "true": 1, "false": 0, "yes": 1, "no": 0, "y": 1, "n": 0, "t": 1, "f": 0}
MIN_READABLE = Fraction(95, 100)
MIN_PER_GROUP = 100
MIN_NUMERIC = 30
SRM_P = 0.001
ALPHA = 0.05
MAX_GROUPS = 6
MAX_GUARDRAILS = 4
MAX_SEGMENT_VALUES = 8


def parse_value(value, kind):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if kind == "binary":
        return BINARY.get(text.lower())
    try:
        return Fraction(exact_number(text))
    except EngineError:
        return None


def _unit_rows(rows, cfg, metrics):
    """One record per user (or per row when there is no user column)."""
    notes = {"no_group": 0, "no_user": 0, "contaminated_users": 0, "contaminated_rows": 0}
    unreadable = Counter()
    per = {}
    users = defaultdict(set)
    for i, row in enumerate(rows):
        g = row.get(cfg["group"]) or ""
        g = str(g).strip()
        if not g:
            notes["no_group"] += 1
            continue
        key = i
        if cfg["user"]:
            u = row.get(cfg["user"])
            u = None if u is None or not str(u).strip() else str(u).strip()
            if u is None:
                notes["no_user"] += 1
                continue
            key = u
            users[u].add(g)
        rec = per.setdefault(
            key, {"group": g, "values": defaultdict(list), "date": None, "segment": None, "rows": 0}
        )
        rec["rows"] += 1
        for m in metrics:
            v = parse_value(row.get(m["column"]), m["kind"])
            if v is None and str(row.get(m["column"]) or "").strip():
                unreadable[m["column"]] += 1
            elif v is None:
                unreadable[m["column"]] += 1
            else:
                rec["values"][m["column"]].append(v)
        if cfg["date"]:
            d = parse_date(row.get(cfg["date"]), cfg["date_format"])
            if d and (rec["date"] is None or d < rec["date"]):
                rec["date"] = d
        if cfg["segment"] and rec["segment"] is None:
            s = str(row.get(cfg["segment"]) or "").strip()
            rec["segment"] = s or None
    for u, groups in users.items():
        if len(groups) > 1:
            notes["contaminated_users"] += 1
            notes["contaminated_rows"] += per[u]["rows"]
            del per[u]
    return per, notes, unreadable


def _metric_value(rec, m):
    vals = rec["values"].get(m["column"])
    if not vals:
        return None
    return Fraction(1 if any(vals) else 0) if m["kind"] == "binary" else sum(vals, Fraction(0))


def _summ(values, kind):
    n = len(values)
    total = sum(values, Fraction(0))
    mean = total / n if n else Fraction(0)
    if kind == "binary":
        var = mean * (1 - mean) * n / (n - 1) if n > 1 else Fraction(0)
    else:
        var = (sum((v - mean) ** 2 for v in values) / (n - 1)) if n > 1 else Fraction(0)
    return {"n": n, "sum": total, "mean": mean, "var": var}


def _compare(c, t, kind):
    if kind == "binary":
        r = stats.two_proportion(int(c["sum"]), c["n"], int(t["sum"]), t["n"])
        test = "two-proportion z-test"
    elif c["n"] >= MIN_NUMERIC and t["n"] >= MIN_NUMERIC:
        r = stats.welch(
            c["n"], float(c["mean"]), float(c["var"]), t["n"], float(t["mean"]), float(t["var"])
        )
        test = "Welch z-test (large samples)"
    else:
        return {
            "test": "too few users",
            "p": None,
            "diff": float(t["mean"] - c["mean"]),
            "low": None,
            "high": None,
        }
    r["test"] = test
    return r


def analyse(rows, cfg):
    groups_seen = Counter(str(r.get(cfg["group"]) or "").strip() for r in rows)
    groups_seen.pop("", None)
    if not 2 <= len(groups_seen) <= MAX_GROUPS:
        raise EngineError(
            f"The group column must have between 2 and {MAX_GROUPS} groups; it has {len(groups_seen)}."
        )
    if cfg["control"] not in groups_seen:
        raise EngineError("The control group was not found in the group column.")
    metrics = [
        {**cfg["primary"], "primary": True},
        *[{**g, "primary": False} for g in cfg["guardrails"]],
    ]
    per, notes, unreadable = _unit_rows(rows, cfg, metrics)
    total_rows = sum(groups_seen.values())
    for m in metrics:
        if Fraction(total_rows - unreadable[m["column"]], total_rows) < MIN_READABLE:
            raise EngineError(
                f"Fewer than 95% of rows have a readable value in '{m['name']}'. Check the column and its type."
            )
    units = Counter(r["group"] for r in per.values())
    names = sorted(units, key=lambda g: (g != cfg["control"], g))
    treatments = [g for g in names if g != cfg["control"]]
    expected = cfg["expected"] or {g: 1 for g in names}
    if set(expected) != set(names):
        raise EngineError("The planned split must list exactly the groups found in the data.")
    total_units = sum(units.values())
    weight = sum(expected.values())
    chi = sum(
        (units[g] - total_units * expected[g] / weight) ** 2 / (total_units * expected[g] / weight)
        for g in names
    )
    srm_p = stats.chi2_sf(chi, len(names) - 1)
    out_metrics = []
    for m in metrics:
        by = {
            g: [
                v
                for r in per.values()
                if r["group"] == g and (v := _metric_value(r, m)) is not None
            ]
            for g in names
        }
        summ = {g: _summ(by[g], m["kind"]) for g in names}
        comps = []
        for t in treatments:
            r = _compare(summ[cfg["control"]], summ[t], m["kind"])
            r["group"] = t
            comps.append(r)
        out_metrics.append({**m, "summary": summ, "comparisons": comps})
    result = {
        "groups": names,
        "control": cfg["control"],
        "units": dict(units),
        "unit_label": "users" if cfg["user"] else "rows",
        "expected": expected,
        "srm": {"chi2": chi, "p": srm_p, "flag": srm_p < SRM_P},
        "notes": notes,
        "metrics": out_metrics,
        "alpha": ALPHA / len(treatments),
        "_per": per,
        "cfg": cfg,
    }
    result["health"] = _health(result)
    result["power"] = _power(result)
    result["novelty"] = _novelty(result) if cfg["date"] else None
    result["segments"] = _segments(result) if cfg["segment"] else None
    result["verdict"] = _verdict(result)
    return result


def _health(r):
    flags = []
    if r["srm"]["flag"]:
        flags.append("split_not_as_planned")
    n = r["notes"]
    kept = sum(r["units"].values())
    if (
        n["contaminated_users"]
        and n["contaminated_users"] / max(1, kept + n["contaminated_users"]) > 0.01
    ):
        flags.append("users_in_both_groups")
    if min(r["units"].values()) < MIN_PER_GROUP:
        flags.append("too_few_users")
    return flags


def _power(r):
    c = r["metrics"][0]["summary"][r["control"]]
    n = min(r["units"].values())
    if n < 2:
        return None
    if r["metrics"][0]["kind"] == "binary":
        p = float(c["mean"])
        mde = 2.8 * math.sqrt(2 * p * (1 - p) / n)
    else:
        mde = 2.8 * math.sqrt(float(c["var"])) * math.sqrt(2 / n)
    return {"per_group": n, "detectable_difference": mde}


def _halves(per, group_names, metric, date_cut, early):
    out = {}
    for g in group_names:
        vals = []
        for rec in per.values():
            if rec["group"] != g or rec["date"] is None or (rec["date"] <= date_cut) != early:
                continue
            v = _metric_value(rec, metric)
            if v is not None:
                vals.append(v)
        out[g] = _summ(vals, metric["kind"])
    return out


def _novelty(r):
    m = r["metrics"][0]
    dates = sorted(rec["date"] for rec in r["_per"].values() if rec["date"] is not None)
    if len(dates) < 4:
        return None
    cut = dates[len(dates) // 2 - 1]
    diffs = []
    for early in (True, False):
        s = _halves(r["_per"], r["groups"], m, cut, early)
        if any(s[g]["n"] < MIN_NUMERIC for g in r["groups"]):
            return None
        t = r["groups"][1]
        diffs.append(s[t]["mean"] - s[r["control"]]["mean"])
    first, later = diffs
    shrank = first != 0 and (later * first < 0 or abs(later) < abs(first) / 2)
    return {
        "treatment": r["groups"][1],
        "first_half": first,
        "second_half": later,
        "flag": bool(shrank),
        "split_date": cut,
    }


def _segments(r):
    m = r["metrics"][0]
    t = r["groups"][1]
    values = Counter(rec["segment"] for rec in r["_per"].values() if rec["segment"])
    out = []
    for seg, _n in values.most_common(MAX_SEGMENT_VALUES):
        s = {}
        for g in (r["control"], t):
            vals = [
                v
                for rec in r["_per"].values()
                if rec["segment"] == seg
                and rec["group"] == g
                and (v := _metric_value(rec, m)) is not None
            ]
            s[g] = _summ(vals, m["kind"])
        if min(s[r["control"]]["n"], s[t]["n"]) >= MIN_NUMERIC:
            out.append(
                {
                    "segment": seg,
                    "diff": s[t]["mean"] - s[r["control"]]["mean"],
                    "n_control": s[r["control"]]["n"],
                    "n_treatment": s[t]["n"],
                }
            )
    if not out:
        return None
    signs = {(d["diff"] > 0) - (d["diff"] < 0) for d in out}
    return {"rows": out, "differ": len(signs - {0}) > 1, "treatment": t}


def _direction(metric, comp, alpha=ALPHA):
    """'better', 'worse' or 'unclear' for a treatment, using the metric's good direction."""
    if comp["p"] is None or comp["p"] >= alpha:
        return "unclear"
    up = comp["diff"] > 0
    return "better" if up == (metric["better"] == "higher") else "worse"


def _verdict(r):
    if r["health"]:
        return {"kind": "unreliable", "reasons": list(r["health"])}
    primary = r["metrics"][0]
    found = [(_direction(primary, c, r["alpha"]), c["group"]) for c in primary["comparisons"]]
    kind, group = next(((d, g) for d, g in found if d != "unclear"), ("unclear", found[0][1]))
    worse = [
        (m["name"], c["group"])
        for m in r["metrics"][1:]
        for c in m["comparisons"]
        if _direction(m, c) == "worse"
    ]
    return {"kind": kind, "group": group, "guardrails_worse": worse}


# ----- independent re-check ----------------------------------------------------------------------


def verify(r):
    checks = []

    def rec(name, ok, expected, got):
        checks.append({"name": name, "ok": bool(ok), "expected": str(expected), "got": str(got)})

    con = duckdb.connect(":memory:")
    try:
        for m in r["metrics"]:
            con.execute("DROP TABLE IF EXISTS u")
            con.execute("CREATE TABLE u(g VARCHAR, v DECIMAL(38,9))")
            rows = []
            for u in r["_per"].values():
                v = _metric_value(u, m)
                if v is not None:
                    rows.append((u["group"], v))
            con.executemany("INSERT INTO u VALUES (?,?)", [(g, Decimal_(v)) for g, v in rows])
            sql = {
                g: (n, s, var)
                for g, n, s, var in con.execute(
                    "SELECT g, count(*), sum(v), var_samp(v::DOUBLE) FROM u GROUP BY g"
                ).fetchall()
            }
            for g, s in m["summary"].items():
                n, tot, var = sql.get(g, (0, 0, None))
                rec(f"{m['name']} / {g}: users", n == s["n"], s["n"], n)
                rec(f"{m['name']} / {g}: sum", Fraction(tot or 0) == s["sum"], s["sum"], tot)
                if var is not None and s["n"] > 1:
                    rec(
                        f"{m['name']} / {g}: spread",
                        abs(var - float(s["var"])) <= 1e-9 * max(1.0, abs(var)),
                        float(s["var"]),
                        var,
                    )
            for c in m["comparisons"]:
                if c["p"] is not None:
                    alt = stats.chi2_sf(c["z"] ** 2, 1)
                    rec(
                        f"{m['name']} / {c['group']}: p-value two ways",
                        abs(alt - c["p"]) <= 1e-9 + 1e-6 * c["p"],
                        c["p"],
                        alt,
                    )
        total = sum(r["units"].values())
        chi = sum(
            (n - total * r["expected"][g] / sum(r["expected"].values())) ** 2
            / (total * r["expected"][g] / sum(r["expected"].values()))
            for g, n in r["units"].items()
        )
        rec("split chi-square", abs(chi - r["srm"]["chi2"]) < 1e-9, r["srm"]["chi2"], chi)
    finally:
        con.close()
    return checks


def Decimal_(v):  # noqa: N802 - exact Fraction -> Decimal for the database
    from decimal import Decimal

    return Decimal(v.numerator) / Decimal(v.denominator)


# ----- words -------------------------------------------------------------------------------------


def _plain(w, value, places=2):
    return number_text(Fraction(value).limit_denominator(10**9), places, w.style)


def _fmt(w, metric, value):
    return percent(Fraction(value) * 100) if metric["kind"] == "binary" else _plain(w, value)


def _pp(w, metric, diff):
    d = Fraction(diff).limit_denominator(10**9)
    if metric["kind"] == "binary":
        return _plain(w, abs(d) * 100, 1) + " percentage points"
    return _plain(w, abs(d))


def compose(context, r):
    w = words.Writer(context, {"measure_kind": "number"})
    out = []
    control = r["control"]
    units = r["unit_label"]
    # health
    facts = {"p": f"{r['srm']['p']:.4f}", **{f"n_{g}": w.count(n) for g, n in r["units"].items()}}
    counts = ", ".join(f"{g} {facts[f'n_{g}']}" for g in r["groups"])
    if r["srm"]["flag"]:
        text = (
            f"The {units} were split as {counts}. That is further from the planned split than chance "
            f"would explain (p = {facts['p']}), so the groups may not be comparable."
        )
    else:
        text = f"The {units} were split as {counts}, consistent with the planned split (p = {facts['p']})."
    out.append(words.finding("split", "Is the split healthy?", text, facts, ["srm"]))
    n = r["notes"]
    if n["contaminated_users"]:
        facts = {"users": w.count(n["contaminated_users"]), "rows": w.count(n["contaminated_rows"])}
        out.append(
            words.finding(
                "contamination",
                "Users in more than one group",
                f"{facts['users']} users appeared in more than one group ({facts['rows']} rows). They were left out.",
                facts,
                ["contamination"],
            )
        )
    # primary and guardrails
    for idx, m in enumerate(r["metrics"]):
        for comp in m["comparisons"]:
            t = comp["group"]
            s_c, s_t = m["summary"][control], m["summary"][t]
            facts = {
                "metric": m["name"],
                "t": t,
                "c": control,
                "vt": _fmt(w, m, s_t["mean"]),
                "vc": _fmt(w, m, s_c["mean"]),
            }
            if comp["p"] is None:
                text = f"On {m['name']}, {t} averaged {facts['vt']} against {facts['vc']} for {control}, but there are too few users for a reliable test."
            else:
                facts.update(
                    level="95%",
                    diff=_pp(w, m, comp["diff"]),
                    low=_pp(w, m, comp["low"]),
                    high=_pp(w, m, comp["high"]),
                    p=f"{comp['p']:.4f}",
                )
                clear = comp["p"] < (r["alpha"] if idx == 0 else ALPHA)
                way = "higher" if comp["diff"] > 0 else "lower" if comp["diff"] < 0 else "the same"
                text = (
                    f"On {m['name']}, {t} had {facts['vt']} against {facts['vc']} for {control}"
                    + (
                        f" ({way} by {facts['diff']}; 95% range {'-' if comp['low'] < 0 else ''}{facts['low']} to {'-' if comp['high'] < 0 else ''}{facts['high']}"
                        if way != "the same"
                        else " (no difference"
                    )
                    + f"). The difference is {'statistically clear' if clear else 'not statistically clear'} (p = {facts['p']})."
                )
            title = f"Main result: {m['name']}" if idx == 0 else f"Guardrail: {m['name']}"
            fid = f"metric_{idx}_{t}"
            out.append(words.finding(fid, title, text, facts, ["metric"]))
    # power
    if r["power"]:
        facts = {
            "n": w.count(r["power"]["per_group"]),
            "mde": _pp(w, r["metrics"][0], r["power"]["detectable_difference"]),
        }
        out.append(
            words.finding(
                "power",
                "How small a difference could this test detect?",
                f"With about {facts['n']} {units} in the smallest group, this test could reliably detect a difference of about {facts['mde']} on {r['metrics'][0]['name']}. Smaller differences may be missed. This is an approximation.",
                facts,
                ["power"],
            )
        )
    nv = r["novelty"]
    if nv:
        facts = {
            "a": _pp(w, r["metrics"][0], nv["first_half"]),
            "b": _pp(w, r["metrics"][0], nv["second_half"]),
            "t": nv["treatment"],
        }
        text = (
            f"The difference for {nv['treatment']} was {facts['a']} in the first half of the test and {facts['b']} in the second half. "
            + (
                "It shrank or reversed, which can mean a novelty effect."
                if nv["flag"]
                else "It held up."
            )
        )
        out.append(words.finding("novelty", "Did the effect fade?", text, facts, ["novelty"]))
    sg = r["segments"]
    if sg:
        parts = ", ".join(
            f"{d['segment']} {'+' if d['diff'] > 0 else '-' if d['diff'] < 0 else ''}{_pp(w, r['metrics'][0], d['diff'])}"
            for d in sg["rows"]
        )
        text = (
            "Differences by group of users (not tested, exploratory): "
            + parts
            + ". "
            + (
                "The direction differs between groups."
                if sg["differ"]
                else "The direction is the same in each group."
            )
        )
        out.append(
            words.finding(
                "segments", "Does it differ for some users?", text, {"parts": parts}, ["segments"]
            )
        )
    # verdict
    v = r["verdict"]
    verdict_text = {
        "unreliable": "No reliable result: "
        + ", ".join(x.replace("_", " ") for x in v.get("reasons", []))
        + ". Fix this before reading the numbers below.",
        "better": f"{v.get('group')} looks better than {control} on {r['metrics'][0]['name']}.",
        "worse": f"{v.get('group')} looks worse than {control} on {r['metrics'][0]['name']}.",
        "unclear": f"No clear difference between {v.get('group', 'the groups')} and {control} on {r['metrics'][0]['name']}.",
    }[v["kind"]]
    if v.get("guardrails_worse"):
        verdict_text += (
            " Guardrail clearly worse: "
            + ", ".join(f"{a} ({b})" for a, b in v["guardrails_worse"])
            + "."
        )
    options = []
    if v["kind"] == "unreliable":
        options.append(
            (
                "Find out why the groups are not as planned (assignment, tracking, filters) before trusting any result.",
                ["health"],
            )
        )
    elif v["kind"] == "unclear" and r["power"]:
        options.append(
            (
                "Run the test longer or with more users if a smaller difference matters to you.",
                ["power"],
            )
        )
    elif v["kind"] == "better":
        options.append(
            (
                "Before deciding, read the guardrail, fading-effect and group-difference notes.",
                ["metric"],
            )
        )
    out.append(
        words.finding(
            "verdict",
            "Reading",
            verdict_text,
            {"metric": r["metrics"][0]["name"], "g": v.get("group", ""), "c": control},
            ["verdict"],
            options,
        )
    )
    out.insert(0, out.pop())  # verdict first
    done = words._checked(out)  # noqa: SLF001
    return done["findings"], done["withheld"]


def public(r, context, checks, kept, withheld, actor, now):
    def pct(x):
        return None if x is None else round(float(x), 6)

    metrics = []
    for m in r["metrics"]:
        metrics.append(
            {
                "name": m["name"],
                "kind": m["kind"],
                "better": m["better"],
                "primary": m["primary"],
                "groups": {
                    g: {"users": s["n"], "mean": str(float(s["mean"])), "sum": str(s["sum"])}
                    for g, s in m["summary"].items()
                },
                "comparisons": [
                    {
                        "group": c["group"],
                        "test": c["test"],
                        "difference": pct(c["diff"]),
                        "low": pct(c["low"]),
                        "high": pct(c["high"]),
                        "p": pct(c["p"]),
                        "reading": _direction(m, c),
                    }
                    for c in m["comparisons"]
                ],
            }
        )
    status = "BLOCKED" if any(not c["ok"] for c in checks) else "VERIFIED"
    return {
        "schema": "experiment/1",
        "generated_at": now,
        "actor": actor,
        "verification": {"status": status, "checks": checks},
        "groups": r["groups"],
        "control": r["control"],
        "unit": r["unit_label"],
        "users_per_group": r["units"],
        "split": {"p": pct(r["srm"]["p"]), "flag": r["srm"]["flag"]},
        "health": r["health"],
        "notes": r["notes"],
        "verdict": r["verdict"],
        "metrics": metrics,
        "findings": [] if status == "BLOCKED" else kept,
        "withheld": withheld,
        "note": "Statistics: two-proportion z-test, or Welch z-test for numbers with 30+ per group. The first metric is the main result; "
        "with several test groups the threshold is divided by their number. Guardrail and group-difference notes are exploratory.",
    }


def html_report(e):
    x = html.escape
    out = [
        "<!doctype html><meta charset='utf-8'><title>A/B test readout</title><body style='font-family:sans-serif;max-width:760px;margin:2em auto'>",
        f"<h1>A/B test readout</h1><p>Numbers: <b>{x(e['verification']['status'])}</b></p>",
    ]
    if e.get("metrics"):
        from . import charts

        out.append(charts.svg(charts.experiment_spec(e)))
    for f in e["findings"]:
        out.append(f"<h3>{x(f['title'])}</h3><p>{x(f['text'])}</p>")
        for o in f["options"]:
            out.append(f"<p><i>{x(o['label'])}:</i> {x(o['text'])}</p>")
    out.append(f"<p style='color:#555'>{x(e['note'])}</p>")
    return "".join(out)
