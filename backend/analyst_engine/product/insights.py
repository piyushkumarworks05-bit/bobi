"""KPIs, findings, evidence and charts computed from the verified table.

Every business number leaves here as a display string, except chart arrays (for plotting).
Each finding is labelled fact, correlation or hypothesis, and carries the rows behind it.
"""

from collections import Counter, defaultdict
from decimal import Decimal

from . import formatting as fmt
from .columns import Columns, as_date, as_number, readable, today

EVIDENCE_ROWS = 50


def _share(part, whole):
    return Decimal(0) if not whole else Decimal(part) / Decimal(whole)


def _change(new, old):
    if not old:
        return None
    return (Decimal(new) - Decimal(old)) / abs(Decimal(old))


def rows_phrase(n, count):
    return f"{count(n)} row" if n == 1 else f"{count(n)} rows"


def _pearson(pairs):
    n = len(pairs)
    if n < 30:
        return None
    xs = [float(a) for a, _ in pairs]
    ys = [float(b) for _, b in pairs]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if not sxx or not syy:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sxx * syy) ** 0.5


def compute(table, project_id, *, currency="INR", exclude_status=True):
    cols = Columns(table)
    money = lambda v: fmt.money(v, currency)  # noqa: E731
    count = lambda v: fmt.count(v, currency)  # noqa: E731
    rev, date_c, cust, status, oid = cols.revenue, cols.date, cols.customer, cols.status, cols.order_id
    names = [cols.name[c] for c in cols.order]

    def evidence_rows(rows):
        return [[("" if r[c] is None else str(r[c])) for c in cols.order] for r in rows[:EVIDENCE_ROWS]]

    warnings = []
    rows = list(table.rows)
    excluded_values = []
    if status and exclude_status:
        import re

        excluded_values = sorted(
            {r[status] for r in rows if r[status] and re.search(r"cancel|return|refund|fail|void", r[status], re.I)}
        )
        if excluded_values:
            dropped = [r for r in rows if r[status] in excluded_values]
            rows = [r for r in rows if r[status] not in excluded_values]
            warnings.append(
                f"{rows_phrase(len(dropped), count)} with status {', '.join(excluded_values)} "
                f"{'is' if len(dropped) == 1 else 'are'} excluded, as you chose."
            )

    value = {r["_row_id"]: (as_number(r[rev]) if rev else None) for r in rows}
    total = sum((v for v in value.values() if v is not None), Decimal(0))

    # Months: future-dated rows and the month still in progress stay out of trends.
    t = today()
    month_of = {}
    first_day = None
    future = 0
    for r in rows:
        d = as_date(r[date_c]) if date_c else None
        if d is None:
            continue
        if d > t:
            future += 1
            continue
        month_of[r["_row_id"]] = fmt.month_key(d)
        first_day = d if first_day is None or d < first_day else first_day
    if future:
        warnings.append(f"{rows_phrase(future, count)} dated after today "
                        f"{'is' if future == 1 else 'are'} left out of trends.")
    current = fmt.month_key(t)
    months = sorted(set(month_of.values()))
    if months and months[-1] == current:
        months = months[:-1]
        warnings.append(
            f"{fmt.month_label(current)} is still in progress, so it is left out of monthly comparisons."
        )
    by_month = defaultdict(list)
    for r in rows:
        m = month_of.get(r["_row_id"])
        if m in months:
            by_month[m].append(r)

    def orders(group):
        return len({r[oid] for r in group}) if oid else len(group)

    def revenue(group):
        return sum((value[r["_row_id"]] for r in group if value[r["_row_id"]] is not None), Decimal(0))

    rev_series = [revenue(by_month[m]) for m in months]
    ord_series = [orders(by_month[m]) for m in months]

    kpis, findings, evidence = [], [], {}
    trend_rev = [fmt.chart_number(v) for v in rev_series[-12:]]
    trend_ord = ord_series[-12:]
    if rev:
        kpis.append({"label": "Total revenue", "value": money(total), "change": None, "trend": trend_rev,
                     "note": f"All {count(len(rows))} counted rows"})
    last = prev = None
    if len(months) >= 1:
        last = months[-1]
        prev = months[-2] if len(months) >= 2 else None
        label = fmt.month_label(last)
        if rev:
            ch = _change(rev_series[-1], rev_series[-2]) if prev else None
            kpis.append({"label": f"Revenue ({label})", "value": money(rev_series[-1]),
                         "change": fmt.percent(ch, signed=True) if ch is not None else None,
                         "trend": trend_rev, "note": f"vs {fmt.month_label(prev)}" if prev else ""})
        ch = _change(ord_series[-1], ord_series[-2]) if prev else None
        kpis.append({"label": f"Orders ({label})", "value": count(ord_series[-1]),
                     "change": fmt.percent(ch, signed=True) if ch is not None else None,
                     "trend": trend_ord, "note": f"vs {fmt.month_label(prev)}" if prev else ""})
        if rev and ord_series[-1]:
            aov = rev_series[-1] / ord_series[-1]
            ch = None
            if prev and ord_series[-2]:
                ch = _change(aov, rev_series[-2] / ord_series[-2])
            kpis.append({"label": "Average order value", "value": money(aov),
                         "change": fmt.percent(ch, signed=True) if ch is not None else None,
                         "trend": [], "note": label})
    elif rev and rows:
        kpis.append({"label": "Average order value", "value": money(total / max(1, orders(rows))),
                     "change": None, "trend": [], "note": "All counted rows"})

    if cust:
        per_customer = Counter(r[cust] for r in rows if r[cust])
        customers = len(per_customer)
        repeaters = {c for c, n in per_customer.items() if n > 1}
        kpis.append({"label": "Customers", "value": count(customers), "change": None, "trend": [], "note": ""})
        if customers:
            share = _share(len(repeaters), customers)
            kpis.append({"label": "Repeat customers", "value": fmt.percent(share), "change": None,
                         "trend": [], "note": "Customers with more than one order"})
            findings.append({
                "id": "f_repeat",
                "title": f"{fmt.percent(share)} of customers ordered more than once",
                "detail": f"{count(len(repeaters))} of {count(customers)} customers placed 2 or more orders.",
                "impact": None, "label": "fact"})
            evidence["f_repeat"] = (
                [r for r in rows if r[cust] in repeaters],
                "Orders from customers with more than one order",
            )
    if status and excluded_values:
        share = _share(len(table.rows) - len(rows), len(table.rows))
        kpis.append({"label": "Returned / cancelled", "value": fmt.percent(share), "change": None,
                     "trend": [], "note": f"Rows marked {', '.join(excluded_values)}"})

    # Biggest month-on-month move, split into order count and order value.
    move = None
    if rev and len(months) >= 2:
        candidates = []
        # A first month that starts part-way through would look like a jump; skip it.
        start = 2 if first_day and first_day.day > 7 and len(months) > 2 else 1
        for i in range(start, len(months)):
            ch = _change(rev_series[i], rev_series[i - 1])
            if ch is not None:
                candidates.append((abs(ch), i, ch))
        if candidates:
            _, i, ch = max(candidates)
            a, b = months[i - 1], months[i]
            r0, r1, o0, o1 = rev_series[i - 1], rev_series[i], ord_series[i - 1], ord_series[i]
            delta = r1 - r0
            aov0 = r0 / o0 if o0 else Decimal(0)
            from_orders = (o1 - o0) * aov0
            from_value = delta - from_orders
            move = (a, b, delta)
            title = f"Biggest monthly change: {fmt.month_label(b)} {fmt.percent(ch, signed=True)} vs {fmt.month_label(a)}"
            findings.append({
                "id": "f_move", "title": title,
                "detail": f"Revenue went from {money(r0)} to {money(r1)} ({fmt.percent(ch, signed=True)}). "
                f"Orders changed {count(o0)} → {count(o1)}. About {money(from_orders)} of the change comes "
                f"from the number of orders and {money(from_value)} from average order value.",
                "impact": money(delta), "label": "fact"})
            evidence["f_move"] = (by_month[b], f"Rows from {fmt.month_label(b)}")

    # Which label drove that move.
    if move:
        a, b, delta = move
        best = None
        for cid in cols.categories:
            per = defaultdict(lambda: [Decimal(0), Decimal(0)])
            for idx, m in enumerate((a, b)):
                for r in by_month[m]:
                    v = value[r["_row_id"]]
                    if v is not None and r[cid]:
                        per[r[cid]][idx] += v
            for label, (x, y) in per.items():
                d = y - x
                if delta and (d > 0) == (delta > 0):
                    share = d / delta
                    if best is None or share > best[0]:
                        best = (share, cid, label, d)
        if best and best[0] >= Decimal("0.3"):
            share, cid, label, d = best
            name = cols.name[cid]
            findings.append({
                "id": "f_driver",
                "title": f"{name} '{label}' explains {fmt.percent(min(share, Decimal(1)), 0)} of the {fmt.month_label(b)} change",
                "detail": f"'{label}' changed by {money(d)} out of a total change of {money(delta)}.",
                "impact": money(d), "label": "fact"})
            driver_rows = [r for r in by_month[b] if r[cid] == label]
            evidence["f_driver"] = (driver_rows, f"Rows from {fmt.month_label(b)} where {name} is '{label}'")
            findings.append({
                "id": "f_hypothesis",
                "title": f"A guess: something changed for {name} '{label}' in {fmt.month_label(b)}",
                "detail": "This is a hypothesis, not a measured fact. A campaign, a price change or a stock "
                f"change in '{label}' could explain it. Check what happened in {fmt.month_label(b)} before acting on it.",
                "impact": None, "label": "hypothesis"})
            evidence["f_hypothesis"] = (driver_rows, f"Rows behind the guess about '{label}'")

    # Concentration: one label carrying a large share of revenue.
    conc = []
    if rev and total:
        for cid in cols.categories:
            sums = defaultdict(Decimal)
            for r in rows:
                v = value[r["_row_id"]]
                if v is not None and r[cid]:
                    sums[r[cid]] += v
            if len(sums) < 3:
                continue
            label, top = max(sums.items(), key=lambda kv: kv[1])
            share = top / total
            if share >= Decimal("0.3"):
                conc.append((share, cid, label, top))
    for share, cid, label, top in sorted(conc, reverse=True)[:2]:
        fid = f"f_conc_{cid}"
        findings.append({
            "id": fid,
            "title": f"'{label}' brings in {fmt.percent(share, 0)} of revenue ({cols.name[cid]})",
            "detail": f"{money(top)} of {money(total)} comes from rows where {cols.name[cid]} is '{label}'.",
            "impact": money(top), "label": "fact"})
        evidence[fid] = ([r for r in rows if r[cid] == label], f"Rows where {cols.name[cid]} is '{label}'")

    # One correlation between two numeric columns, when it is clear enough to mention.
    numeric = [c for c in cols.order if cols.kind[c] == "numeric" and c != rev]
    best = None
    for i, x in enumerate(numeric):
        for y in numeric[i + 1 :]:
            pairs = [(as_number(r[x]), as_number(r[y])) for r in rows]
            pairs = [(p, q) for p, q in pairs if p is not None and q is not None]
            corr = _pearson(pairs)
            if corr is not None and abs(corr) >= 0.2 and (best is None or abs(corr) > abs(best[0])):
                best = (corr, x, y)
    if best:
        corr, x, y = best
        word = "higher" if corr > 0 else "lower"
        findings.append({
            "id": "f_corr",
            "title": f"Rows with higher '{cols.name[x]}' tend to have {word} '{cols.name[y]}'",
            "detail": f"The two move together (correlation {fmt.plain(Decimal(str(round(corr, 2))))}). "
            "This shows they are related, not that one causes the other.",
            "impact": None, "label": "correlation"})
        evidence["f_corr"] = (rows, f"Rows used for '{cols.name[x]}' and '{cols.name[y]}'")

    for f in findings:
        f["evidence_url"] = f"/api/v1/projects/{project_id}/evidence/{f['id']}"

    parts = []
    if rev:
        parts.append(f"Across {count(len(rows))} counted rows, total revenue is {money(total)}.")
    else:
        parts.append(f"Your verified data has {count(len(rows))} counted rows. I couldn't find a revenue column, so the numbers below are counts.")
    if rev and last and prev:
        ch = _change(rev_series[-1], rev_series[-2])
        if ch is not None:
            parts.append(f"{fmt.month_label(last)} revenue was {money(rev_series[-1])}, "
                         f"{fmt.percent(ch, signed=True)} vs {fmt.month_label(prev)}.")
    for f in findings:
        if f["id"] in ("f_move", "f_driver"):
            parts.append(f["title"][0].upper() + f["title"][1:] + ".")

    charts = []

    def chart(cid, title, kind, x, name, raw, label, whole=False):
        return {"id": cid, "title": title, "type": kind, "x": x,
                "series": [{"name": name, "values": [fmt.chart_number(v) for v in raw],
                            "labels": [label(v) for v in raw]}],
                "y_ticks": fmt.axis_ticks(raw, label, whole=whole)}

    x = [fmt.month_label(m) for m in months]
    if months:
        if rev:
            charts.append(chart("ch_rev", "Revenue by month", "line", x, "Revenue", rev_series, money))
        charts.append(chart("ch_orders", "Orders by month", "bar", x, "Orders", ord_series, count, whole=True))
    for cid in cols.categories:
        sums = defaultdict(Decimal)
        for r in rows:
            if not r[cid]:
                continue
            v = value[r["_row_id"]] if rev else Decimal(1)
            if v is not None:
                sums[r[cid]] += v
        top = sorted(sums.items(), key=lambda kv: -kv[1])[:8]
        if len(top) < 2:
            continue
        measure = "Revenue" if rev else "Rows"
        charts.append(chart(f"ch_{cid}", f"{measure} by {readable(cols.name[cid])}", "bar", [k for k, _ in top],
                            measure, [v for _, v in top], money if rev else count, whole=not rev))

    insights = {
        "summary": " ".join(parts),
        "warnings": warnings,
        "kpis": kpis,
        "definitions": {
            "revenue_column": cols.name.get(rev, "") if rev else "",
            "date_column": cols.name.get(date_c, "") if date_c else "",
            "currency": currency,
        },
        "findings": findings,
    }
    stored_evidence = {
        fid: {"columns": names, "rows": evidence_rows(ev_rows),
              "note": f"{note} (first {EVIDENCE_ROWS} shown)" if len(ev_rows) > EVIDENCE_ROWS else note}
        for fid, (ev_rows, note) in evidence.items()
    }
    return insights, {"charts": charts}, stored_evidence
