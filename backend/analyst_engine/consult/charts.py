"""Charts drawn from already-verified numbers (no new calculation happens here).

A chart is a small description (a "spec"); ``svg`` draws it for the HTML report and ``drawing`` draws
the same spec for the PDF. Values are only scaled and labelled, never re-computed.
"""

from __future__ import annotations

from html import escape

BLUE, GREY, ORANGE, RED, GREEN = "#1f5f8b", "#b9c4cc", "#c26a1b", "#b3382c", "#2c7a4b"


def _short(x, n=12):
    x = str(x)
    return x if len(x) <= n else x[: n - 1] + "…"


def trend_spec(b):
    """Period totals as a line, with the estimated next period and its 95% range when one was given."""
    complete = [p for p in b.get("periods", []) if p["complete"]]
    if len(complete) < 2:
        return None
    spec = {
        "type": "line",
        "title": f"{b['measure']['label'].capitalize()} by {b.get('granularity', 'period')}",
        "labels": [p["label"] for p in complete],
        "values": [float(p["total"]) for p in complete],
        "displays": [p["display"] for p in complete],
        "forecast": None,
    }
    t = (b.get("deeper") or {}).get("trend")
    if t and t.get("steady"):
        spec["forecast"] = {
            "label": t["next_period"],
            "value": float(t["forecast"]),
            "low": None if t["low"] is None else float(t["low"]),
            "high": float(t["high"]),
        }
    return spec


def change_spec(b):
    """Which groups added to or took away from the latest change (first dimension that has any)."""
    ch = b.get("change")
    if not ch:
        return None
    for seg in ch.get("by_segment", []):
        vals = sorted(seg["values"], key=lambda v: -abs(float(v["delta"])))[:8]
        if vals:
            return {
                "type": "hbars",
                "title": f"What changed from {ch['previous']['label']} to {ch['current']['label']}, by {seg['dimension'].lower()}",
                "labels": [v["value"] for v in vals],
                "values": [float(v["delta"]) for v in vals],
                "displays": [v["display"] for v in vals],
            }
    return None


def funnel_spec(f):
    steps = f["steps"]
    return {
        "type": "hbars",
        "title": "People who reached each step",
        "labels": [s["step"] for s in steps],
        "values": [float(s["users"]) for s in steps],
        "displays": [str(s["users"]) for s in steps],
        "plain": True,
    }


def experiment_spec(e):
    m = e["metrics"][0]
    groups = m["groups"]
    return {
        "type": "hbars",
        "title": f"{m['name']} by group (average)",
        "labels": list(groups),
        "values": [float(g["mean"]) for g in groups.values()],
        "displays": [
            f"{float(g['mean']) * 100:.1f}%" if m["kind"] == "binary" else f"{float(g['mean']):.2f}"
            for g in groups.values()
        ],
        "plain": True,
    }


def specs_for_briefing(b):
    return [s for s in (trend_spec(b), change_spec(b)) if s]


# ---------- SVG ----------


def svg(spec):
    if spec["type"] == "line":
        return _svg_line(spec)
    return _svg_hbars(spec)


def _svg_line(s):
    labels, vals = list(s["labels"]), list(s["values"])
    fc = s["forecast"]
    n = len(vals) + (1 if fc else 0)
    w, h, left, top, bottom = max(360, 56 * n + 60), 190, 20, 26, 150
    hi = max(vals + ([fc["high"]] if fc else []))
    lo = min(0.0, min(vals))
    span = (hi - lo) or 1.0
    y = lambda v: bottom - (v - lo) / span * (bottom - top)  # noqa: E731
    x = lambda i: left + 28 + i * (w - left - 56) / max(1, n - 1)  # noqa: E731
    alt = f"{s['title']}: " + "; ".join(f"{a} {d}" for a, d in zip(labels, s["displays"]))
    out = [
        f'<figure style="margin:8px 0"><svg viewBox="0 0 {w} {h}" role="img" aria-label="{escape(alt)}" width="100%" font-family="sans-serif">',
        f'<text x="{left}" y="14" font-size="11" font-weight="bold">{escape(s["title"])}</text>',
        f'<line x1="{left}" y1="{y(0):.1f}" x2="{w - 10}" y2="{y(0):.1f}" stroke="#d0d7de"/>',
    ]
    pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vals))
    out.append(f'<polyline fill="none" stroke="{BLUE}" stroke-width="2" points="{pts}"/>')
    for i, v in enumerate(vals):
        out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="3" fill="{BLUE}"/>')
        out.append(
            f'<text x="{x(i):.1f}" y="{y(v) - 7:.1f}" font-size="8" text-anchor="middle">{escape(s["displays"][i])}</text>'
        )
        out.append(
            f'<text x="{x(i):.1f}" y="{bottom + 14}" font-size="8" text-anchor="middle">{escape(_short(labels[i]))}</text>'
        )
    if fc:
        i = len(vals)
        out.append(
            f'<line x1="{x(i - 1):.1f}" y1="{y(vals[-1]):.1f}" x2="{x(i):.1f}" y2="{y(fc["value"]):.1f}" stroke="{ORANGE}" stroke-dasharray="4 3" stroke-width="2"/>'
        )
        lo_v = fc["low"] if fc["low"] is not None else lo
        out.append(
            f'<line x1="{x(i):.1f}" y1="{y(lo_v):.1f}" x2="{x(i):.1f}" y2="{y(fc["high"]):.1f}" stroke="{ORANGE}" stroke-width="3" opacity="0.55"/>'
        )
        out.append(
            f'<circle cx="{x(i):.1f}" cy="{y(fc["value"]):.1f}" r="3.5" fill="white" stroke="{ORANGE}" stroke-width="2"/>'
        )
        out.append(
            f'<text x="{x(i):.1f}" y="{bottom + 14}" font-size="8" text-anchor="middle">{escape(_short(fc["label"]))}</text>'
        )
        out.append(
            f'<text x="{w - 10}" y="{h - 4}" font-size="8" text-anchor="end" fill="{ORANGE}">Dashed: estimate with 95% range (not a verified fact)</text>'
        )
    out.append("</svg></figure>")
    return "".join(out)


def _svg_hbars(s):
    labels, vals, disp = s["labels"], s["values"], s["displays"]
    rows = len(vals)
    w, row_h, top = 560, 24, 24
    h = top + rows * row_h + 8
    lo, hi = min(0.0, min(vals)), max(0.0, max(vals))
    span = (hi - lo) or 1.0
    plot_l, plot_r = 160, w - 80
    x = lambda v: plot_l + (v - lo) / span * (plot_r - plot_l)  # noqa: E731
    alt = f"{s['title']}: " + "; ".join(f"{a} {d}" for a, d in zip(labels, disp))
    out = [
        f'<figure style="margin:8px 0"><svg viewBox="0 0 {w} {h}" role="img" aria-label="{escape(alt)}" width="100%" font-family="sans-serif">',
        f'<text x="4" y="14" font-size="11" font-weight="bold">{escape(s["title"])}</text>',
        f'<line x1="{x(0):.1f}" y1="{top}" x2="{x(0):.1f}" y2="{h - 6}" stroke="#d0d7de"/>',
    ]
    for i, (lab, v, d) in enumerate(zip(labels, vals, disp)):
        yy = top + i * row_h
        colour = BLUE if s.get("plain") else (GREEN if v >= 0 else RED)
        x0, x1 = sorted((x(0), x(v)))
        out.append(
            f'<rect x="{x0:.1f}" y="{yy + 3}" width="{max(1.0, x1 - x0):.1f}" height="{row_h - 8}" fill="{colour}"/>'
        )
        out.append(
            f'<text x="{plot_l - 6}" y="{yy + row_h / 2 + 3}" font-size="9" text-anchor="end">{escape(_short(lab, 24))}</text>'
        )
        tx = x1 + 4 if v >= 0 or s.get("plain") else x0 - 4
        out.append(
            f'<text x="{tx:.1f}" y="{yy + row_h / 2 + 3}" font-size="9" text-anchor="{"start" if v >= 0 or s.get("plain") else "end"}">{escape(d)}</text>'
        )
    out.append("</svg></figure>")
    return "".join(out)


# ---------- PDF (same specs, drawn with reportlab) ----------


def drawing(spec, font="Helvetica", max_width=470):
    d = _draw(spec, font)
    if d.width > max_width:
        k = max_width / d.width
        d.scale(k, k)
        d.width, d.height = d.width * k, d.height * k
    return d


def _draw(spec, font):
    from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
    from reportlab.lib import colors

    C = colors.HexColor
    if spec["type"] == "line":
        labels, vals, fc = spec["labels"], spec["values"], spec["forecast"]
        n = len(vals) + (1 if fc else 0)
        w, h, bottom, top = max(360, 56 * n + 60), 190, 40, 160
        hi = max(vals + ([fc["high"]] if fc else []))
        lo = min(0.0, min(vals))
        span = (hi - lo) or 1.0
        y = lambda v: bottom + (v - lo) / span * (top - bottom)  # noqa: E731
        x = lambda i: 48 + i * (w - 96) / max(1, n - 1)  # noqa: E731
        d = Drawing(w, h)
        d.add(String(4, h - 12, spec["title"], fontName=font, fontSize=10))
        d.add(Line(20, y(0), w - 10, y(0), strokeColor=C("#d0d7de")))
        d.add(
            PolyLine(
                [c for i, v in enumerate(vals) for c in (x(i), y(v))],
                strokeColor=C(BLUE),
                strokeWidth=2,
            )
        )
        for i, v in enumerate(vals):
            d.add(
                String(
                    x(i),
                    y(v) + 6,
                    spec["displays"][i],
                    fontName=font,
                    fontSize=7,
                    textAnchor="middle",
                )
            )
            d.add(
                String(
                    x(i),
                    bottom - 14,
                    _short(labels[i]),
                    fontName=font,
                    fontSize=7,
                    textAnchor="middle",
                )
            )
        if fc:
            i = len(vals)
            d.add(
                Line(
                    x(i - 1),
                    y(vals[-1]),
                    x(i),
                    y(fc["value"]),
                    strokeColor=C(ORANGE),
                    strokeDashArray=[4, 3],
                    strokeWidth=2,
                )
            )
            lo_v = fc["low"] if fc["low"] is not None else lo
            d.add(Line(x(i), y(lo_v), x(i), y(fc["high"]), strokeColor=C(ORANGE), strokeWidth=3))
            d.add(
                String(
                    x(i),
                    bottom - 14,
                    _short(fc["label"]),
                    fontName=font,
                    fontSize=7,
                    textAnchor="middle",
                )
            )
            d.add(
                String(
                    w - 10,
                    4,
                    "Dashed: estimate with 95% range (not a verified fact)",
                    fontName=font,
                    fontSize=7,
                    textAnchor="end",
                    fillColor=C(ORANGE),
                )
            )
        return d
    labels, vals, disp = spec["labels"], spec["values"], spec["displays"]
    rows, row_h = len(vals), 18
    w, h = 520, 24 + rows * row_h + 6
    lo, hi = min(0.0, min(vals)), max(0.0, max(vals))
    span = (hi - lo) or 1.0
    pl, pr = 150, w - 80
    x = lambda v: pl + (v - lo) / span * (pr - pl)  # noqa: E731
    d = Drawing(w, h)
    d.add(String(4, h - 12, spec["title"], fontName=font, fontSize=10))
    for i, (lab, v, t) in enumerate(zip(labels, vals, disp)):
        yy = h - 24 - (i + 1) * row_h + 3
        x0, x1 = sorted((x(0), x(v)))
        colour = BLUE if spec.get("plain") else (GREEN if v >= 0 else RED)
        d.add(Rect(x0, yy, max(1.0, x1 - x0), row_h - 7, fillColor=C(colour), strokeColor=None))
        d.add(
            String(pl - 6, yy + 2, _short(lab, 24), fontName=font, fontSize=7.5, textAnchor="end")
        )
        right = v >= 0 or spec.get("plain")
        d.add(
            String(
                x1 + 4 if right else x0 - 4,
                yy + 2,
                t,
                fontName=font,
                fontSize=7.5,
                textAnchor="start" if right else "end",
            )
        )
    return d
