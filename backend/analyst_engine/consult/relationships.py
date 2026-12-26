"""Relationships between columns: correlation, "what moves together with this metric" (linear and
logistic regression), group comparisons (t-test, ANOVA, chi-square) and outliers.

Rules that keep this honest:
- Nothing here says one thing *causes* another. Wording is "goes with / moves together with".
- Each analysis refuses (with a plain reason) when it cannot be trusted: too few rows, columns that
  repeat each other, a yes/no outcome that a column predicts perfectly, too many unreadable values.
- Every result is re-checked by an independent route in SQL. A mismatch blocks the result.
- Regression is also tested on rows held back from the fit; a big drop is flagged as overfitting.
"""

from __future__ import annotations

import html
import math

import duckdb
import numpy as np
import pandas as pd

from ..errors import EngineError
from . import stats, words
from .experiment import parse_value

MIN_READABLE = 0.90
MIN_COMPLETE = 0.80
MAX_ROWS = 300_000
MAX_LEVELS = 8
MAX_GROUP_LEVELS = 12
MIN_GROUP_ROWS = 5
MIN_PAIR_ROWS = 30
Z95 = 1.959963984540054
LABEL_WARN = "This shows what moves together. It does not show what causes what."


# ---------- small helpers ----------


def _g(x):
    x = float(x)
    if abs(x) >= 1000:
        return f"{x:,.0f}"
    if abs(x) >= 10:
        return f"{x:.1f}"
    if abs(x) >= 1:
        return f"{x:.2f}"
    return f"{x:.3f}"


def _p(p):
    return "less than 0.001" if p < 0.001 else f"{p:.3f}"


def _pct(x):
    return f"{x * 100:.1f}%"


def _read(rows, key, kind):
    """Values of one column. Returns (values, unreadable_count). None marks a missing/unreadable cell."""
    out, bad = [], 0
    for r in rows:
        v = r.get(key)
        if v is None or not str(v).strip():
            out.append(None)
            bad += 1
            continue
        if kind == "number":
            f = parse_value(v, "number")
            if f is None:
                out.append(None)
                bad += 1
            else:
                out.append(float(f))
        elif kind == "binary":
            b = parse_value(v, "binary")
            if b is None:
                out.append(None)
                bad += 1
            else:
                out.append(float(b))
        else:
            out.append(str(v).strip())
    return out, bad


def _db(df):
    con = duckdb.connect(":memory:")
    con.register("d", df)
    return con


def _check(checks, name, ok, expected, got):
    checks.append({"name": name, "ok": bool(ok), "expected": str(expected), "got": str(got)})


def _close(a, b, rel=1e-8, ab=1e-9):
    return abs(a - b) <= ab + rel * max(abs(a), abs(b))


# ---------- correlation ----------


def correlations(rows, names, columns):
    data, notes = {}, []
    for c in columns:
        vals, bad = _read(rows, c, "number")
        if len(rows) == 0 or (len(rows) - bad) / len(rows) < MIN_READABLE:
            raise EngineError(f"Fewer than 90% of the values in '{names[c]}' are numbers.")
        arr = np.array([np.nan if v is None else v for v in vals])
        if np.nanstd(arr) == 0:
            raise EngineError(
                f"'{names[c]}' has the same value in every row, so it cannot be compared."
            )
        data[c] = arr
    pairs, skipped = [], []
    cols = list(columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            a, b = data[cols[i]], data[cols[j]]
            ok = ~np.isnan(a) & ~np.isnan(b)
            n = int(ok.sum())
            if n < MIN_PAIR_ROWS:
                skipped.append((names[cols[i]], names[cols[j]], n))
                continue
            x, y = a[ok], b[ok]
            if np.std(x) == 0 or np.std(y) == 0:
                skipped.append((names[cols[i]], names[cols[j]], n))
                continue
            r = float(np.corrcoef(x, y)[0, 1])
            r = max(-1.0, min(1.0, r))
            t = r * math.sqrt((n - 2) / max(1e-300, 1 - r * r)) if abs(r) < 1 else float("inf")
            p = stats.t_two_sided_p(t, n - 2) if math.isfinite(t) else 0.0
            z = math.atanh(min(0.999999999, abs(r))) * (1 if r >= 0 else -1)
            se = 1 / math.sqrt(n - 3) if n > 3 else float("inf")
            lo, hi = math.tanh(z - Z95 * se), math.tanh(z + Z95 * se)
            l1, h1 = np.percentile(x, [1, 99])
            l2, h2 = np.percentile(y, [1, 99])
            keep = (x >= l1) & (x <= h1) & (y >= l2) & (y <= h2)
            rt = None
            if keep.sum() >= MIN_PAIR_ROWS and np.std(x[keep]) > 0 and np.std(y[keep]) > 0:
                rt = float(np.corrcoef(x[keep], y[keep])[0, 1])
            pairs.append(
                {
                    "a": cols[i],
                    "b": cols[j],
                    "a_name": names[cols[i]],
                    "b_name": names[cols[j]],
                    "n": n,
                    "r": r,
                    "low": lo,
                    "high": hi,
                    "p": p,
                    "r_trimmed": rt,
                    "extreme_driven": rt is not None and abs(r - rt) > 0.2,
                }
            )
    if not pairs:
        raise EngineError("No pair of these columns has at least 30 rows with both values present.")
    m = len(pairs)
    for q in pairs:
        q["clear"] = q["p"] < 0.05 / m
    pairs.sort(key=lambda q: -abs(q["r"]))
    return {
        "mode": "correlations",
        "rows": len(rows),
        "pairs": pairs,
        "tested": m,
        "skipped": skipped,
        "_data": data,
        "notes": notes,
    }


def verify_correlations(r):
    checks = []
    df = pd.DataFrame({k: v for k, v in r["_data"].items()})
    con = _db(df)
    try:
        for q in r["pairs"]:
            a, b = q["a"], q["b"]
            n, corr = con.execute(
                f'SELECT count(*), corr("{a}", "{b}") FROM d WHERE NOT isnan("{a}") AND NOT isnan("{b}")'
            ).fetchone()
            _check(checks, f"{q['a_name']} and {q['b_name']}: rows", n == q["n"], q["n"], n)
            _check(
                checks,
                f"{q['a_name']} and {q['b_name']}: correlation",
                corr is not None and _close(corr, q["r"], 1e-9, 1e-12),
                q["r"],
                corr,
            )
            alt = (
                stats.f_sf(q["r"] ** 2 * (q["n"] - 2) / max(1e-300, 1 - q["r"] ** 2), 1, q["n"] - 2)
                if abs(q["r"]) < 1
                else 0.0
            )
            _check(
                checks,
                f"{q['a_name']} and {q['b_name']}: p-value two ways",
                _close(alt, q["p"], 1e-6, 1e-12),
                q["p"],
                alt,
            )
    finally:
        con.close()
    return checks


def compose_correlations(r):
    out = []
    shown = r["pairs"][:6]
    for k, q in enumerate(shown):
        strength = (
            "very strongly"
            if abs(q["r"]) >= 0.8
            else "strongly"
            if abs(q["r"]) >= 0.6
            else "moderately"
            if abs(q["r"]) >= 0.4
            else "weakly"
            if abs(q["r"]) >= 0.2
            else "barely"
        )
        way = "move up and down together" if q["r"] > 0 else "move in opposite directions"
        f = {
            "a": q["a_name"],
            "b": q["b_name"],
            "r": _g(q["r"]),
            "lo": _g(q["low"]),
            "hi": _g(q["high"]),
            "n": str(q["n"]),
            "p": _p(q["p"]),
            "level": "95%",
            "strength": strength,
            "way": way,
        }
        if q["clear"]:
            tmpl = "{a} and {b} {way} {strength} (correlation {r}; {level} range {lo} to {hi}; {n} rows; p {p}). The link is statistically clear."
        else:
            tmpl = "{a} and {b} show a {strength} link (correlation {r}; {level} range {lo} to {hi}; {n} rows; p {p}), but it is not statistically clear after allowing for the number of pairs tested."
        opts = []
        if q["extreme_driven"]:
            f["rt"] = _g(q["r_trimmed"])
            tmpl += " Without the most extreme one percent of values the correlation is {rt}, so a few rows drive much of it."
            opts.append(
                ("Look at the few extreme rows before relying on this link.", ["correlation"])
            )
        out.append(
            words.finding(
                f"corr_{k}",
                f"{q['a_name']} and {q['b_name']}",
                tmpl.format(**f),
                f,
                ["correlation"],
                opts,
            )
        )
    f = {
        "m": str(r["tested"]),
        "c": str(sum(q["clear"] for q in r["pairs"])),
        "rows": str(r["rows"]),
    }
    tmpl = "{m} pairs of columns were compared across {rows} rows; {c} are statistically clear after allowing for the number of comparisons. Correlation measures straight-line links only and does not show cause."
    if r["skipped"]:
        f["s"] = str(len(r["skipped"]))
        tmpl += " {s} pairs were skipped because fewer than thirty rows had both values."
    out.append(
        words.finding("corr_summary", "How to read this", tmpl.format(**f), f, ["correlation"])
    )
    return out


# ---------- regression: drivers ----------


def _design(rows, names, target, target_kind, predictors, interactions=()):
    """Complete-case design matrix. predictors: [{'column', 'kind'}]. Returns dict with X, y, terms."""
    total = len(rows)
    if total > MAX_ROWS:
        raise EngineError(
            "This table has more than 300,000 rows. Filter it to the part you want to study first."
        )
    y_raw, bad = _read(rows, target, target_kind)
    if total == 0 or (total - bad) / total < MIN_READABLE:
        raise EngineError(
            f"Fewer than 90% of the values in '{names[target]}' can be read as {'yes/no' if target_kind == 'binary' else 'numbers'}."
        )
    cols, kinds = {}, {}
    for p in predictors:
        vals, b = _read(rows, p["column"], p["kind"])
        if (total - b) / total < MIN_READABLE:
            raise EngineError(
                f"Fewer than 90% of the values in '{names[p['column']]}' can be read as {'numbers' if p['kind'] == 'number' else 'categories'}."
            )
        cols[p["column"]], kinds[p["column"]] = vals, p["kind"]
    keep = [
        i
        for i in range(total)
        if y_raw[i] is not None and all(cols[c][i] is not None for c in cols)
    ]
    if len(keep) / total < MIN_COMPLETE:
        raise EngineError(
            "Fewer than 80% of the rows have a value in every chosen column, so the result would describe only part of the data."
        )
    y = np.array([y_raw[i] for i in keep], dtype=float)
    terms, mats, drops, numeric = [], [], [], {}
    for p in predictors:
        c = p["column"]
        vals = [cols[c][i] for i in keep]
        if p["kind"] == "number":
            arr = np.array(vals, dtype=float)
            if np.std(arr) == 0:
                raise EngineError(
                    f"'{names[c]}' has the same value in every usable row, so it cannot explain anything."
                )
            terms.append(
                {"name": names[c], "column": c, "kind": "number", "sd": float(np.std(arr, ddof=1))}
            )
            mats.append(arr)
            numeric[c] = (arr, len(mats) - 1)
        else:
            levels = {}
            for v in vals:
                levels[v] = levels.get(v, 0) + 1
            if len(levels) < 2:
                raise EngineError(f"'{names[c]}' has only one category in the usable rows.")
            if len(levels) > MAX_LEVELS:
                raise EngineError(
                    f"'{names[c]}' has {len(levels)} different categories; use a column with at most {MAX_LEVELS} or group them first."
                )
            base = sorted(levels, key=lambda k: (-levels[k], k))[0]
            drops.append((names[c], base))
            for lv in sorted(levels):
                if lv == base:
                    continue
                terms.append(
                    {
                        "name": f"{names[c]} = {lv}",
                        "column": c,
                        "kind": "category",
                        "level": lv,
                        "baseline": base,
                        "rows_in_level": levels[lv],
                    }
                )
                mats.append(np.array([1.0 if v == lv else 0.0 for v in vals]))
    inter = []
    for pair in interactions:
        a, b = pair
        if a == b or a not in numeric or b not in numeric:
            raise EngineError("An interaction needs two different columns that are both chosen as numbers.")
        xa, xb = numeric[a][0], numeric[b][0]
        prod = (xa - xa.mean()) * (xb - xb.mean())
        if np.std(prod) == 0:
            raise EngineError(f"'{names[a]}' and '{names[b]}' cannot form an interaction (no variation).")
        terms.append(
            {
                "name": f"{names[a]} × {names[b]}",
                "column": None,
                "kind": "interaction",
                "a": names[a],
                "b": names[b],
                "sd": float(np.std(prod, ddof=1)),
            }
        )
        inter.append({"a": xa.copy(), "b": xb.copy(), "j": len(mats)})
        mats.append(prod)
    X = np.column_stack(mats)
    return {
        "X": X,
        "y": y,
        "terms": terms,
        "total": total,
        "used": len(keep),
        "baselines": drops,
        "inter": inter,
    }


def _qr_fit(X1, y):
    """OLS through QR. Returns beta, residuals, XtX_inverse, hat diagonal."""
    n, p = X1.shape
    if np.linalg.matrix_rank(X1) < p:
        raise EngineError(
            "Two or more of the chosen columns repeat each other exactly (one can be worked out from the others), so the effect of each cannot be separated. Remove one of them."
        )
    Q, R = np.linalg.qr(X1)
    Ri = np.linalg.inv(R)
    beta = Ri @ (Q.T @ y)
    resid = y - X1 @ beta
    return beta, resid, Ri @ Ri.T, np.sum(Q * Q, axis=1)


def _vifs(X):
    out = []
    n, k = X.shape
    for j in range(k):
        others = (
            np.column_stack([np.ones(n), np.delete(X, j, axis=1)]) if k > 1 else np.ones((n, 1))
        )
        b, *_ = np.linalg.lstsq(others, X[:, j], rcond=None)
        res = X[:, j] - others @ b
        sst = float(((X[:, j] - X[:, j].mean()) ** 2).sum())
        r2 = 1 - float(res @ res) / sst if sst > 0 else 0.0
        out.append(float("inf") if r2 >= 1 - 1e-12 else 1 / (1 - r2))
    return out


def _holdout(n):
    idx = np.arange(n)
    return idx % 5 == 4


def drivers_linear(rows, names, target, predictors, interactions=()):
    d = _design(rows, names, target, "number", predictors, interactions)
    X, y, terms, n = d["X"], d["y"], d["terms"], d["used"]
    k = X.shape[1]
    if n < max(30, 10 * k):
        raise EngineError(
            f"Only {n} usable rows for {k} terms. At least {max(30, 10 * k)} are needed to say anything reliable."
        )
    if np.std(y) == 0:
        raise EngineError(f"'{names[target]}' has the same value in every usable row.")
    X1 = np.column_stack([np.ones(n), X])
    beta, resid, XtXi, hat = _qr_fit(X1, y)
    dfe = n - k - 1
    sse = float(resid @ resid)
    sst = float(((y - y.mean()) ** 2).sum())
    s2 = sse / dfe
    se = np.sqrt(np.diag(XtXi) * s2)
    tcrit = stats.t_quantile(0.95, dfe)
    vifs = _vifs(X)
    coefs = []
    for j, term in enumerate(terms, start=1):
        t = beta[j] / se[j] if se[j] > 0 else float("inf")
        coefs.append(
            {
                **term,
                "coef": float(beta[j]),
                "se": float(se[j]),
                "t": float(t),
                "p": stats.t_two_sided_p(float(t), dfe),
                "low": float(beta[j] - tcrit * se[j]),
                "high": float(beta[j] + tcrit * se[j]),
                "vif": vifs[j - 1],
                "std_effect": float(beta[j] * term["sd"]) if term["kind"] == "number" else None,
            }
        )
    r2 = 1 - sse / sst
    adj = 1 - (1 - r2) * (n - 1) / dfe
    fstat = (r2 / k) / ((1 - r2) / dfe) if r2 < 1 else float("inf")
    cook = (resid**2 / ((k + 1) * s2)) * hat / np.maximum(1e-300, (1 - hat) ** 2)
    out_r2 = None
    test = _holdout(n)
    if (~test).sum() >= max(30, 10 * k) and test.sum() >= 20:
        try:
            b2, *_ = np.linalg.lstsq(X1[~test], y[~test], rcond=None)
            if np.linalg.matrix_rank(X1[~test]) == k + 1:
                pr = X1[test] @ b2
                den = float(((y[test] - y[~test].mean()) ** 2).sum())
                out_r2 = 1 - float(((y[test] - pr) ** 2).sum()) / den if den > 0 else None
        except np.linalg.LinAlgError:
            out_r2 = None
    return {
        "mode": "drivers",
        "kind": "number",
        "target": names[target],
        "n": n,
        "rows": d["total"],
        "k": k,
        "coefs": coefs,
        "intercept": float(beta[0]),
        "r2": r2,
        "adj_r2": adj,
        "f": fstat,
        "f_p": stats.f_sf(fstat, k, dfe) if math.isfinite(fstat) else 0.0,
        "dfe": dfe,
        "out_r2": out_r2,
        "influential": int((cook > 1).sum()),
        "max_cook": float(cook.max()),
        "baselines": d["baselines"],
        "sse": sse,
        "sst": sst,
        "_X": X,
        "_y": y,
        "_beta": beta,
        "_inter": d["inter"],
        "interactions": [t["name"] for t in terms if t["kind"] == "interaction"],
    }


def _logit_fit(X1, y, max_iter=80):
    n, p = X1.shape
    base = y.mean()
    beta = np.zeros(p)
    beta[0] = math.log(base / (1 - base))

    def ll_of(b):
        eta = X1 @ b
        return float(np.sum(y * eta - np.logaddexp(0, eta)))

    ll = ll_of(beta)
    for _ in range(max_iter):
        eta = X1 @ beta
        mu = 1 / (1 + np.exp(-eta))
        W = mu * (1 - mu)
        H = X1.T @ (X1 * W[:, None])
        g = X1.T @ (y - mu)
        try:
            step = np.linalg.solve(H, g)
        except np.linalg.LinAlgError as exc:
            raise EngineError(
                "The yes/no model could not be fitted; some columns may repeat each other."
            ) from exc
        t = 1.0
        while t > 1e-8:
            cand = beta + t * step
            new = ll_of(cand)
            if new >= ll - 1e-12:
                break
            t /= 2
        beta, moved, ll = beta + t * step, float(np.max(np.abs(t * step))), new
        if moved < 1e-11:
            break
    else:
        raise EngineError("The yes/no model did not settle on an answer. Try fewer columns.")
    eta = X1 @ beta
    if np.max(np.abs(eta)) > 30 or np.max(np.abs(beta)) > 25:
        raise EngineError(
            "One or more columns predict the yes/no outcome almost perfectly, so the model cannot give sensible numbers. Check whether a column is really the outcome in disguise (for example, a column filled in after the outcome happened)."
        )
    mu = 1 / (1 + np.exp(-eta))
    W = mu * (1 - mu)
    cov = np.linalg.inv(X1.T @ (X1 * W[:, None]))
    return beta, cov, ll


def _auc(score, y):
    pos, neg = int(y.sum()), int((1 - y).sum())
    if pos == 0 or neg == 0:
        return None
    ranks = pd.Series(score).rank().to_numpy()
    return float((ranks[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def drivers_logistic(rows, names, target, predictors, interactions=()):
    d = _design(rows, names, target, "binary", predictors, interactions)
    X, y, terms, n = d["X"], d["y"], d["terms"], d["used"]
    k = X.shape[1]
    events, non = int(y.sum()), int((1 - y).sum())
    need = max(20, 10 * k)
    if min(events, non) < need:
        raise EngineError(
            f"Only {min(events, non)} rows have the rarer outcome. At least {need} are needed to judge {k} columns reliably."
        )
    X1 = np.column_stack([np.ones(n), X])
    if np.linalg.matrix_rank(X1) < k + 1:
        raise EngineError(
            "Two or more of the chosen columns repeat each other exactly. Remove one of them."
        )
    beta, cov, ll = _logit_fit(X1, y)
    p0 = y.mean()
    ll0 = float(n * (p0 * math.log(p0) + (1 - p0) * math.log(1 - p0)))
    se = np.sqrt(np.diag(cov))
    vifs = _vifs(X)
    coefs = []
    for j, term in enumerate(terms, start=1):
        z = float(beta[j] / se[j])
        coefs.append(
            {
                **term,
                "coef": float(beta[j]),
                "se": float(se[j]),
                "z": z,
                "p": stats.norm_two_sided_p(z),
                "odds": math.exp(beta[j]),
                "odds_low": math.exp(beta[j] - Z95 * se[j]),
                "odds_high": math.exp(beta[j] + Z95 * se[j]),
                "vif": vifs[j - 1],
            }
        )
    auc = acc = base_acc = None
    test = _holdout(n)
    if int(y[~test].sum()) >= need and int((1 - y[~test]).sum()) >= need and test.sum() >= 40:
        try:
            b2, _, _ = _logit_fit(X1[~test], y[~test])
            score = 1 / (1 + np.exp(-(X1[test] @ b2)))
            auc = _auc(score, y[test])
            acc = float(np.mean((score >= 0.5) == (y[test] == 1)))
            base_acc = float(max(y[test].mean(), 1 - y[test].mean()))
        except EngineError:
            auc = None
    return {
        "mode": "drivers",
        "kind": "binary",
        "target": names[target],
        "n": n,
        "rows": d["total"],
        "k": k,
        "coefs": coefs,
        "intercept": float(beta[0]),
        "events": events,
        "non_events": non,
        "mcfadden": 1 - ll / ll0,
        "ll": ll,
        "auc": auc,
        "accuracy": acc,
        "baseline_accuracy": base_acc,
        "baselines": d["baselines"],
        "_X": X,
        "_y": y,
        "_beta": beta,
        "_inter": d["inter"],
        "interactions": [t["name"] for t in terms if t["kind"] == "interaction"],
    }


def verify_drivers(r):
    checks = []
    X, y, beta = r["_X"], r["_y"], r["_beta"]
    k = X.shape[1]
    df = pd.DataFrame({f"x{j}": X[:, j] for j in range(k)})
    df["y"] = y
    con = _db(df)
    try:
        eta = (
            f"({float(beta[0])!r}"
            + "".join(f" + ({float(beta[j + 1])!r})*x{j}" for j in range(k))
            + ")"
        )
        n = con.execute("SELECT count(*) FROM d").fetchone()[0]
        _check(checks, "Rows used", n == r["n"], r["n"], n)
        for t_, it in zip([t for t in r["coefs"] if t["kind"] == "interaction"], r.get("_inter", [])):
            idf = pd.DataFrame({"a": it["a"], "b": it["b"], "x": X[:, it["j"]]})
            icon = duckdb.connect(":memory:")
            try:
                icon.register("idf", idf)
                worst = icon.execute(
                    "SELECT max(abs(x - ca * cb)) / greatest(1, max(abs(x))) FROM "
                    "(SELECT x, a - avg(a) OVER () AS ca, b - avg(b) OVER () AS cb FROM idf)"
                ).fetchone()[0]
            finally:
                icon.close()
            _check(checks, f"{t_['name']}: product of centred columns", worst <= 1e-9, "about 0", worst)
        if r["kind"] == "number":
            sums = con.execute(
                f"SELECT sum(y-{eta}), "
                + ", ".join(f"sum(x{j}*(y-{eta}))" for j in range(k))
                + f", sum((y-{eta})*(y-{eta})) FROM d"
            ).fetchone()
            sse = sums[k + 1]
            _check(
                checks,
                "Errors add up to zero (normal equations)",
                abs(sums[0]) <= 1e-6 * math.sqrt(n * max(sse, 1e-300)) + 1e-9,
                "about 0",
                sums[0],
            )
            for j in range(k):
                sx2 = con.execute(f"SELECT sum(x{j}*x{j}) FROM d").fetchone()[0]
                ok = abs(sums[1 + j]) <= 1e-6 * math.sqrt(sx2 * max(sse, 1e-300)) + 1e-9
                _check(
                    checks,
                    f"{r['coefs'][j]['name']}: no leftover pattern in the errors",
                    ok,
                    "about 0",
                    sums[1 + j],
                )
            _check(checks, "Squared errors match", _close(sse, r["sse"], 1e-8, 1e-9), r["sse"], sse)
            sy, syy = con.execute("SELECT sum(y), sum(y*y) FROM d").fetchone()
            sst = syy - sy * sy / n
            _check(
                checks,
                "Share explained matches",
                _close(1 - sse / sst, r["r2"], 1e-8, 1e-8),
                r["r2"],
                1 - sse / sst,
            )
            if k == 1:
                slope, icpt, rsq = con.execute(
                    "SELECT regr_slope(y, x0), regr_intercept(y, x0), regr_r2(y, x0) FROM d"
                ).fetchone()
                _check(
                    checks,
                    "Slope matches SQL",
                    _close(slope, r["coefs"][0]["coef"], 1e-8, 1e-10),
                    r["coefs"][0]["coef"],
                    slope,
                )
                _check(
                    checks,
                    "Intercept matches SQL",
                    _close(icpt, r["intercept"], 1e-8, 1e-8),
                    r["intercept"],
                    icpt,
                )
                _check(
                    checks,
                    "Share explained matches SQL",
                    _close(rsq, r["r2"], 1e-8, 1e-8),
                    r["r2"],
                    rsq,
                )
            for c in r["coefs"]:
                if math.isfinite(c["t"]):
                    alt = stats.f_sf(c["t"] ** 2, 1, r["dfe"])
                    _check(
                        checks,
                        f"{c['name']}: p-value two ways",
                        _close(alt, c["p"], 1e-6, 1e-12),
                        c["p"],
                        alt,
                    )
        else:
            mu = f"(1/(1+exp(-{eta})))"
            sums = con.execute(
                f"SELECT sum(y-{mu}), "
                + ", ".join(f"sum(x{j}*(y-{mu}))" for j in range(k))
                + f", sum(y*{eta} - ln(1+exp({eta}))) FROM d"
            ).fetchone()
            _check(
                checks,
                "Fitted rate matches the data rate (score equations)",
                abs(sums[0]) <= 1e-6 * n + 1e-9,
                "about 0",
                sums[0],
            )
            for j in range(k):
                sx2 = con.execute(f"SELECT sum(x{j}*x{j}) FROM d").fetchone()[0]
                _check(
                    checks,
                    f"{r['coefs'][j]['name']}: fit is at its best point",
                    abs(sums[1 + j]) <= 1e-6 * math.sqrt(n * sx2) + 1e-9,
                    "about 0",
                    sums[1 + j],
                )
            _check(
                checks,
                "Fit quality matches SQL",
                _close(sums[k + 1], r["ll"], 1e-8, 1e-6),
                r["ll"],
                sums[k + 1],
            )
            ev = con.execute("SELECT sum(y) FROM d").fetchone()[0]
            _check(
                checks,
                "Outcome count matches",
                int(round(ev)) == r["events"],
                r["events"],
                int(round(ev)),
            )
    finally:
        con.close()
    return checks


def _warn_drivers(r):
    w = []
    if any(c["vif"] >= 10 for c in r["coefs"]):
        w.append("overlapping_columns")
    if r["kind"] == "number":
        if r["out_r2"] is not None and (
            r["r2"] - r["out_r2"] > 0.15 or (r["out_r2"] < 0 and r["r2"] - r["out_r2"] > 0.05)
        ):
            w.append("may_be_overfit")
        if r["influential"] > 0:
            w.append("influential_rows")
    else:
        if r["auc"] is not None and r["auc"] < 0.55:
            w.append("barely_better_than_a_coin_flip")
    r["warnings"] = w
    return w


def compose_drivers(r):
    _warn_drivers(r)
    t = r["target"]
    out = []
    ordered = sorted(r["coefs"], key=lambda c: c["p"])
    if r["kind"] == "number":
        f = {"t": t, "r2": _pct(r["r2"]), "n": str(r["n"]), "k": str(r["k"]), "fp": _p(r["f_p"])}
        tmpl = "Together, the chosen columns account for {r2} of the differences in {t} across {n} rows (overall test p {fp}). That is how well they line up with {t}, not proof that they move it."
        if r["out_r2"] is not None:
            f["o"] = _pct(max(0.0, r["out_r2"]))
            tmpl += " On rows held back from the fit they account for {o}."
        out.append(
            words.finding(
                "drivers_fit",
                f"How well do these columns line up with {t}?",
                tmpl.format(**f),
                f,
                ["regression"],
            )
        )
        for k_, c in enumerate(ordered):
            clear = c["p"] < 0.05 / max(1, r["k"])
            if c["kind"] == "number":
                f = {
                    "x": c["name"],
                    "t": t,
                    "e": _g(abs(c["std_effect"])),
                    "d": "higher" if c["coef"] > 0 else "lower",
                    "u": _g(c["coef"]),
                    "lo": _g(c["low"]),
                    "hi": _g(c["high"]),
                    "p": _p(c["p"]),
                    "level": "95%",
                    "sd": _g(c["sd"]),
                }
                tmpl = "Rows where {x} is higher by one typical step ({sd}) tend to have {t} {d} by about {e}, with the other chosen columns held the same. Per single unit of {x} the change is {u} ({level} range {lo} to {hi}; p {p})."
            elif c["kind"] == "interaction":
                f = {
                    "x": c["name"],
                    "a": c["a"],
                    "b": c["b"],
                    "t": t,
                    "u": _g(c["coef"]),
                    "lo": _g(c["low"]),
                    "hi": _g(c["high"]),
                    "p": _p(c["p"]),
                    "level": "95%",
                }
                tmpl = "Does the link between {a} and {t} depend on {b}? The combined term {x} has a coefficient of {u} ({level} range {lo} to {hi}; p {p}). Above zero means the link between {a} and {t} is stronger where {b} is higher; below zero means it is weaker."
            else:
                f = {
                    "x": c["name"],
                    "t": t,
                    "b": c["baseline"],
                    "d": "higher" if c["coef"] > 0 else "lower",
                    "u": _g(abs(c["coef"])),
                    "lo": _g(c["low"]),
                    "hi": _g(c["high"]),
                    "p": _p(c["p"]),
                    "level": "95%",
                    "n": str(c["rows_in_level"]),
                }
                tmpl = "Compared with the most common group ({b}), rows with {x} ({n} rows) have {t} {d} by about {u} ({level} range {lo} to {hi}; p {p}), with the other chosen columns held the same."
            tmpl += " " + (
                "This is statistically clear." if clear else "This is not statistically clear."
            )
            opts = []
            if c["vif"] >= 10:
                f["v"] = _g(c["vif"])
                tmpl += " This column overlaps heavily with others (overlap score {v}), so its own effect is hard to separate."
                opts.append(
                    (
                        "Remove one of the overlapping columns and run it again to see if this result holds.",
                        ["regression"],
                    )
                )
            out.append(
                words.finding(
                    f"driver_{k_}", f"{c['name']}", tmpl.format(**f), f, ["regression"], opts
                )
            )
        if "may_be_overfit" in r["warnings"]:
            f = {"a": _pct(r["r2"]), "b": _pct(max(0.0, r["out_r2"]))}
            out.append(
                words.finding(
                    "overfit",
                    "Possible overfitting",
                    "The columns account for {a} of the differences on the rows used to fit, but only {b} on rows held back. The model may be fitting noise.".format(
                        **f
                    ),
                    f,
                    ["regression"],
                    [("Use fewer columns or more rows, then run it again.", ["regression"])],
                )
            )
        if "influential_rows" in r["warnings"]:
            f = {"c": str(r["influential"])}
            out.append(
                words.finding(
                    "influence",
                    "A few rows have a large pull",
                    "{c} rows have an unusually large pull on the result. Check them before relying on the numbers.".format(
                        **f
                    ),
                    f,
                    ["regression"],
                )
            )
    else:
        f = {"t": t, "n": str(r["n"]), "e": str(r["events"]), "m": _pct(r["mcfadden"])}
        tmpl = "{e} of {n} rows have {t}. The chosen columns improve on the plain average by {m} (a rough fit score; higher is better)."
        if r["auc"] is not None:
            f["a"] = _g(r["auc"])
            f["acc"] = _pct(r["accuracy"])
            f["base"] = _pct(r["baseline_accuracy"])
            tmpl += " On rows held back from the fit, the model ranked a row with the outcome above one without it {a} of the time (one half would be a coin flip), and called {acc} correctly against {base} for always guessing the common answer."
        out.append(
            words.finding(
                "drivers_fit",
                f"How well do these columns line up with {t}?",
                tmpl.format(**f),
                f,
                ["regression"],
            )
        )
        for k_, c in enumerate(ordered):
            clear = c["p"] < 0.05 / max(1, r["k"])
            f = {
                "x": c["name"],
                "t": t,
                "o": _g(c["odds"]),
                "lo": _g(c["odds_low"]),
                "hi": _g(c["odds_high"]),
                "p": _p(c["p"]),
                "level": "95%",
            }
            if c["kind"] == "number":
                f["sd"] = _g(c["sd"])
                f["o"] = _g(math.exp(c["coef"] * c["sd"]))
                f["lo"] = _g(math.exp((c["coef"] - Z95 * c["se"]) * c["sd"]))
                f["hi"] = _g(math.exp((c["coef"] + Z95 * c["se"]) * c["sd"]))
                tmpl = "Each rise of one typical step ({sd}) in {x} goes with the odds of {t} being multiplied by {o} ({level} range {lo} to {hi}; p {p}), other chosen columns held the same."
            elif c["kind"] == "interaction":
                f["a"], f["b"] = c["a"], c["b"]
                f["o"] = _g(c["odds"])
                tmpl = "Does the link between {a} and {t} depend on {b}? For each one-unit rise in the combined term {x}, the odds of {t} are multiplied by {o} ({level} range {lo} to {hi}; p {p}). Above 1 means the link between {a} and {t} is stronger where {b} is higher; below 1 means it is weaker."
            else:
                f["b"] = c["baseline"]
                tmpl = "Rows with {x} have odds of {t} that are {o} times those of the most common group ({b}) ({level} range {lo} to {hi}; p {p}), other chosen columns held the same."
            tmpl += " " + (
                "This is statistically clear." if clear else "This is not statistically clear."
            )
            opts = []
            if c["vif"] >= 10:
                opts.append(
                    ("Remove one of the overlapping columns and run it again.", ["regression"])
                )
            out.append(
                words.finding(
                    f"driver_{k_}", f"{c['name']}", tmpl.format(**f), f, ["regression"], opts
                )
            )
    out.append(
        words.finding(
            "drivers_read",
            "How to read this",
            (
                "Odds multiplied by a number above one mean the outcome is more likely; below one, less likely. "
                if r["kind"] == "binary"
                else ""
            )
            + "These are links found in this data. They do not show that changing one column would change the other.",
            {},
            ["regression"],
        )
    )
    return out


# ---------- compare groups ----------


def compare_numeric(rows, names, value, group):
    vals, bad = _read(rows, value, "number")
    grp, badg = _read(rows, group, "category")
    n = len(rows)
    if n == 0 or (n - bad) / n < MIN_READABLE:
        raise EngineError(f"Fewer than 90% of the values in '{names[value]}' are numbers.")
    if (n - badg) / n < MIN_READABLE:
        raise EngineError(f"Fewer than 90% of the rows have a value in '{names[group]}'.")
    by = {}
    for v, g in zip(vals, grp):
        if v is not None and g is not None:
            by.setdefault(g, []).append(v)
    small = {g: len(v) for g, v in by.items() if len(v) < MIN_GROUP_ROWS}
    by = {g: v for g, v in by.items() if len(v) >= MIN_GROUP_ROWS}
    if len(by) < 2:
        raise EngineError("At least two groups with five or more rows each are needed.")
    if len(by) > MAX_GROUP_LEVELS:
        raise EngineError(f"'{names[group]}' has more than {MAX_GROUP_LEVELS} usable groups.")
    summary = {
        g: {
            "n": len(v),
            "mean": float(np.mean(v)),
            "var": float(np.var(v, ddof=1)),
            "sd": float(np.std(v, ddof=1)),
        }
        for g, v in by.items()
    }
    all_v = np.concatenate([np.array(v) for v in by.values()])
    res = {
        "mode": "compare",
        "kind": "number_by_group",
        "value": names[value],
        "group": names[group],
        "groups": summary,
        "left_out_small": small,
        "n": int(len(all_v)),
        "_by": by,
    }
    if len(by) == 2:
        (g1, a), (g2, b) = sorted(by.items(), key=lambda kv: kv[0])
        m1, m2, v1, v2, n1, n2 = (
            np.mean(a),
            np.mean(b),
            np.var(a, ddof=1),
            np.var(b, ddof=1),
            len(a),
            len(b),
        )
        se2 = v1 / n1 + v2 / n2
        if se2 == 0:
            raise EngineError("Both groups have no spread at all, so they cannot be compared.")
        t = (m2 - m1) / math.sqrt(se2)
        df = se2**2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
        tc = stats.t_quantile(0.95, df)
        res.update(
            test="Welch t-test",
            g1=g1,
            g2=g2,
            diff=float(m2 - m1),
            low=float(m2 - m1 - tc * math.sqrt(se2)),
            high=float(m2 - m1 + tc * math.sqrt(se2)),
            t=float(t),
            df=float(df),
            p=stats.t_two_sided_p(float(t), df),
        )
    else:
        k = len(by)
        grand = float(all_v.mean())
        ssb = sum(len(v) * (float(np.mean(v)) - grand) ** 2 for v in by.values())
        ssw = sum(float(((np.array(v) - np.mean(v)) ** 2).sum()) for v in by.values())
        N = len(all_v)
        if ssw == 0:
            raise EngineError("There is no spread inside the groups, so they cannot be compared.")
        F = (ssb / (k - 1)) / (ssw / (N - k))
        res.update(
            test="One-way ANOVA",
            f=float(F),
            df1=k - 1,
            df2=N - k,
            p=stats.f_sf(float(F), k - 1, N - k),
            eta2=float(ssb / (ssb + ssw)),
            ssb=float(ssb),
            ssw=float(ssw),
        )
    return res


def compare_categories(rows, names, a, b):
    va, bad_a = _read(rows, a, "category")
    vb, bad_b = _read(rows, b, "category")
    n = len(rows)
    if n == 0 or (n - bad_a) / n < MIN_READABLE or (n - bad_b) / n < MIN_READABLE:
        raise EngineError("Fewer than 90% of the rows have a value in both columns.")
    pairs = [(x, y) for x, y in zip(va, vb) if x is not None and y is not None]
    la, lb = sorted({x for x, _ in pairs}), sorted({y for _, y in pairs})
    if not (2 <= len(la) <= MAX_GROUP_LEVELS and 2 <= len(lb) <= MAX_GROUP_LEVELS):
        raise EngineError(f"Each column needs between two and {MAX_GROUP_LEVELS} different values.")
    obs = np.zeros((len(la), len(lb)))
    for x, y in pairs:
        obs[la.index(x), lb.index(y)] += 1
    total = obs.sum()
    exp = np.outer(obs.sum(1), obs.sum(0)) / total
    chi = float(((obs - exp) ** 2 / exp).sum())
    df = (len(la) - 1) * (len(lb) - 1)
    small = float((exp < 5).mean())
    resid = (obs - exp) / np.sqrt(exp)
    i, j = np.unravel_index(np.argmax(np.abs(resid)), resid.shape)
    return {
        "mode": "compare",
        "kind": "category_by_category",
        "a": names[a],
        "b": names[b],
        "n": int(total),
        "chi2": chi,
        "df": df,
        "p": stats.chi2_sf(chi, df),
        "cramers_v": float(math.sqrt(chi / (total * (min(len(la), len(lb)) - 1)))),
        "small_cells": small,
        "biggest": {
            "a": la[i],
            "b": lb[j],
            "observed": int(obs[i, j]),
            "expected": float(exp[i, j]),
        },
        "levels_a": la,
        "levels_b": lb,
        "_pairs": pairs,
        "_obs": obs,
    }


def verify_compare(r):
    checks = []
    if r["kind"] == "number_by_group":
        rows = [(g, v) for g, vs in r["_by"].items() for v in vs]
        con = _db(pd.DataFrame(rows, columns=["g", "v"]))
        try:
            sql = {
                g: (n, m, var)
                for g, n, m, var in con.execute(
                    "SELECT g, count(*), avg(v), var_samp(v) FROM d GROUP BY g"
                ).fetchall()
            }
            for g, s in r["groups"].items():
                n, m, var = sql[g]
                _check(checks, f"{g}: rows", n == s["n"], s["n"], n)
                _check(checks, f"{g}: average", _close(m, s["mean"], 1e-9, 1e-9), s["mean"], m)
                _check(checks, f"{g}: spread", _close(var, s["var"], 1e-8, 1e-9), s["var"], var)
            if r["test"] == "One-way ANOVA":
                N = sum(sql[g][0] for g in sql)
                grand = sum(sql[g][0] * sql[g][1] for g in sql) / N
                ssb = sum(sql[g][0] * (sql[g][1] - grand) ** 2 for g in sql)
                ssw = sum((sql[g][0] - 1) * sql[g][2] for g in sql)
                F = (ssb / (len(sql) - 1)) / (ssw / (N - len(sql)))
                _check(
                    checks, "F statistic from SQL totals", _close(F, r["f"], 1e-8, 1e-9), r["f"], F
                )
            else:
                (n1, m1, v1), (n2, m2, v2) = sql[r["g1"]], sql[r["g2"]]
                t = (m2 - m1) / math.sqrt(v1 / n1 + v2 / n2)
                _check(
                    checks, "t statistic from SQL totals", _close(t, r["t"], 1e-8, 1e-9), r["t"], t
                )
                alt = stats.f_sf(t * t, 1, r["df"])
                _check(checks, "p-value two ways", _close(alt, r["p"], 1e-6, 1e-12), r["p"], alt)
        finally:
            con.close()
    else:
        con = _db(pd.DataFrame(r["_pairs"], columns=["a", "b"]))
        try:
            cnt = {
                (a, b): n
                for a, b, n in con.execute("SELECT a, b, count(*) FROM d GROUP BY a, b").fetchall()
            }
            la, lb = r["levels_a"], r["levels_b"]
            ok = all(
                cnt.get((x, y), 0) == r["_obs"][i, j]
                for i, x in enumerate(la)
                for j, y in enumerate(lb)
            )
            _check(
                checks,
                "Every cell count matches SQL",
                ok,
                "all equal",
                "all equal" if ok else "differs",
            )
            tot = sum(cnt.values())
            ra = {x: sum(cnt.get((x, y), 0) for y in lb) for x in la}
            cb = {y: sum(cnt.get((x, y), 0) for x in la) for y in lb}
            chi = sum(
                (cnt.get((x, y), 0) - ra[x] * cb[y] / tot) ** 2 / (ra[x] * cb[y] / tot)
                for x in la
                for y in lb
            )
            _check(
                checks,
                "Chi-square from SQL counts",
                _close(chi, r["chi2"], 1e-8, 1e-9),
                r["chi2"],
                chi,
            )
            _check(checks, "Rows", tot == r["n"], r["n"], tot)
        finally:
            con.close()
    return checks


def compose_compare(r):
    out = []
    if r["kind"] == "number_by_group":
        v, g = r["value"], r["group"]
        means = "; ".join(
            f"{k} {_g(s['mean'])} ({s['n']} rows)" for k, s in sorted(r["groups"].items())
        )
        f = {"v": v, "g": g, "means": means}
        out.append(
            words.finding(
                "compare_means",
                f"Average {v} by {g}",
                "Average {v} for each {g}: {means}.".format(**f),
                f,
                ["compare"],
            )
        )
        if r["test"] == "Welch t-test":
            f = {
                "v": v,
                "g1": r["g1"],
                "g2": r["g2"],
                "d": _g(abs(r["diff"])),
                "dir": "higher" if r["diff"] > 0 else "lower",
                "lo": _g(r["low"]),
                "hi": _g(r["high"]),
                "p": _p(r["p"]),
                "level": "95%",
            }
            tmpl = (
                "{g2} averages {d} {dir} than {g1} on {v} ({level} range {lo} to {hi}; p {p}). "
                + (
                    "The difference is statistically clear."
                    if r["p"] < 0.05
                    else "The difference is not statistically clear."
                )
            )
        else:
            f = {"v": v, "g": g, "p": _p(r["p"]), "e": _pct(r["eta2"]), "F": _g(r["f"])}
            tmpl = (
                "Taken together, the {g} groups differ on {v}: F {F}, p {p}. "
                + (
                    "That is statistically clear"
                    if r["p"] < 0.05
                    else "That is not statistically clear"
                )
                + ", and {g} accounts for {e} of the spread in {v}. This test does not say which groups differ from which."
            )
        if r["left_out_small"]:
            f["s"] = str(len(r["left_out_small"]))
            tmpl += " {s} groups with fewer than five rows were left out."
        out.append(
            words.finding(
                "compare_test", f"Do {v} differ by {g}?", tmpl.format(**f), f, ["compare"]
            )
        )
    else:
        a, b = r["a"], r["b"]
        bg = r["biggest"]
        f = {
            "a": a,
            "b": b,
            "n": str(r["n"]),
            "chi": _g(r["chi2"]),
            "df": str(r["df"]),
            "p": _p(r["p"]),
            "v": _g(r["cramers_v"]),
            "ba": bg["a"],
            "bb": bg["b"],
            "o": str(bg["observed"]),
            "e": _g(bg["expected"]),
        }
        tmpl = (
            "{a} and {b} are linked in {n} rows (chi-square {chi}, {df} degrees of freedom, p {p}; strength {v} where zero is none and one is complete). "
            if r["p"] < 0.05
            else "No statistically clear link between {a} and {b} in {n} rows (chi-square {chi}, {df} degrees of freedom, p {p}; strength {v}). "
        )
        tmpl += "The biggest gap is {ba} with {bb}: {o} rows against about {e} expected if they were unrelated."
        opts = []
        if r["small_cells"] > 0.2:
            tmpl += " Many combinations have very few rows, so the p-value is only approximate."
            opts.append(
                ("Group rare values together or collect more rows, then run it again.", ["compare"])
            )
        out.append(
            words.finding(
                "compare_chi", f"Is {a} linked to {b}?", tmpl.format(**f), f, ["compare"], opts
            )
        )
    out.append(
        words.finding(
            "compare_read",
            "How to read this",
            "A statistically clear difference means it is unlikely to be chance alone. It does not show why the groups differ.",
            {},
            ["compare"],
        )
    )
    return out


# ---------- outliers ----------


def outliers(rows, names, columns):
    res, data = [], {}
    for c in columns:
        vals, bad = _read(rows, c, "number")
        if len(rows) == 0 or (len(rows) - bad) / len(rows) < MIN_READABLE:
            raise EngineError(f"Fewer than 90% of the values in '{names[c]}' are numbers.")
        arr = np.array([v for v in vals if v is not None])
        if len(arr) < 20:
            raise EngineError(f"'{names[c]}' has fewer than 20 numbers.")
        q1, q3 = np.percentile(arr, [25, 75])
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        below, above = int((arr < lo).sum()), int((arr > hi).sum())
        data[c] = arr
        res.append(
            {
                "column": c,
                "name": names[c],
                "n": int(len(arr)),
                "q1": float(q1),
                "q3": float(q3),
                "low": float(lo),
                "high": float(hi),
                "below": below,
                "above": above,
                "min": float(arr.min()),
                "max": float(arr.max()),
                "mean": float(arr.mean()),
                "median": float(np.median(arr)),
            }
        )
    return {"mode": "outliers", "rows": len(rows), "columns": res, "_data": data}


def verify_outliers(r):
    checks = []
    for c in r["columns"]:
        con = _db(pd.DataFrame({"v": r["_data"][c["column"]]}))
        try:
            q1, q3, n, below, above, mn, mx = con.execute(
                f"SELECT quantile_cont(v, 0.25), quantile_cont(v, 0.75), count(*), sum(CASE WHEN v < {c['low']!r} THEN 1 ELSE 0 END), "
                f"sum(CASE WHEN v > {c['high']!r} THEN 1 ELSE 0 END), min(v), max(v) FROM d"
            ).fetchone()
            _check(
                checks,
                f"{c['name']}: quartiles",
                _close(q1, c["q1"], 1e-9, 1e-9) and _close(q3, c["q3"], 1e-9, 1e-9),
                f"{c['q1']}, {c['q3']}",
                f"{q1}, {q3}",
            )
            _check(
                checks,
                f"{c['name']}: counts outside the range",
                int(below or 0) == c["below"] and int(above or 0) == c["above"],
                f"{c['below']}, {c['above']}",
                f"{below}, {above}",
            )
            _check(
                checks,
                f"{c['name']}: smallest and largest",
                _close(mn, c["min"], 1e-12, 1e-12) and _close(mx, c["max"], 1e-12, 1e-12),
                f"{c['min']}, {c['max']}",
                f"{mn}, {mx}",
            )
        finally:
            con.close()
    return checks


def compose_outliers(r):
    out = []
    for k, c in enumerate(r["columns"]):
        cnt = c["below"] + c["above"]
        f = {
            "c": c["name"],
            "n": str(c["n"]),
            "k": str(cnt),
            "lo": _g(c["low"]),
            "hi": _g(c["high"]),
            "mx": _g(c["max"]),
            "mn": _g(c["min"]),
            "mean": _g(c["mean"]),
            "med": _g(c["median"]),
            "s": _pct(cnt / c["n"]),
        }
        if cnt == 0:
            tmpl = "No value of {c} falls outside the usual range ({lo} to {hi}) across {n} values. Smallest {mn}, largest {mx}."
            opts = []
        else:
            tmpl = "{k} of {n} values of {c} ({s}) fall outside the usual range ({lo} to {hi}). Smallest {mn}, largest {mx}; average {mean} against a middle value of {med}."
            opts = [
                (
                    "Check whether the unusual values are real (a big order) or mistakes (an extra zero) before they enter an average.",
                    ["outliers"],
                )
            ]
        out.append(
            words.finding(
                f"outlier_{k}",
                f"Unusual values in {c['name']}",
                tmpl.format(**f),
                f,
                ["outliers"],
                opts,
            )
        )
    out.append(
        words.finding(
            "outlier_read",
            "How to read this",
            "The usual range is the middle half of values extended by one and a half times its width on each side. Unusual values are not wrong by themselves.",
            {},
            ["outliers"],
        )
    )
    return out


# ---------- shared output ----------

VERIFY = {
    "correlations": verify_correlations,
    "drivers": verify_drivers,
    "compare": verify_compare,
    "outliers": verify_outliers,
}
COMPOSE = {
    "correlations": compose_correlations,
    "drivers": compose_drivers,
    "compare": compose_compare,
    "outliers": compose_outliers,
}


def _plain(x):
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items() if not str(k).startswith("_")}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, (np.floating, np.integer)):
        x = x.item()
    if isinstance(x, float):
        return None if not math.isfinite(x) else float(f"{x:.12g}")
    return x


def finish(result, actor, now):
    checks = VERIFY[result["mode"]](result)
    findings = COMPOSE[result["mode"]](result)
    done = words._checked(findings)  # noqa: SLF001
    ok = all(c["ok"] for c in checks)
    body = _plain({k: v for k, v in result.items()})
    body.update(
        findings=done["findings"] if ok else [],
        withheld=done["withheld"],
        verification={"status": "VERIFIED" if ok else "BLOCKED", "checks": checks},
        created_by=actor,
        created_at=now,
        note=LABEL_WARN,
        honesty=[
            LABEL_WARN,
            "Rows with a missing or unreadable value in a chosen column are left out of that analysis and counted.",
        ],
    )
    return body


def html_report(e):
    x = html.escape
    out = [
        "<!doctype html><meta charset='utf-8'><title>Relationships</title><body style='font-family:sans-serif;max-width:760px;margin:2em auto'>",
        f"<h1>Relationships in the data</h1><p>Numbers: <b>{x(e['verification']['status'])}</b></p>",
    ]
    for f in e["findings"]:
        out.append(f"<h3>{x(f['title'])}</h3><p>{x(f['text'])}</p>")
        for o in f["options"]:
            out.append(f"<p><i>{x(o['label'])}:</i> {x(o['text'])}</p>")
    out.append(f"<p style='color:#555'>{x(e['note'])}</p>")
    return "".join(out)
