"""Module 8b chart specifications. Joins refer to stored view-model facts only."""

from fractions import Fraction

from .view import lint

LIMIT = 8
SECTIONS = {
    "comparison": ("Before and after", "Change and daily variation"),
    "waterfall": ("Driver waterfall", "Driver decomposition"),
    "segments": ("Segment contributions", "Segment contributions"),
    "timeline": ("Metric by stored time bucket", "Timing and one-off events"),
    "hypotheses": ("Hypothesis shares", "Ranked hypotheses and unexplained share"),
}


def field(card, name, default=None):
    return next((f["value"] for f in card["fields"] if f["label"] == name), default)


def compact(label, length=32):
    return lint(label if len(label) <= length else label[:length - 1].rstrip() + "…")


class ChartBuilder:
    def __init__(self, view, max_categories):
        self.view = view
        self.sections = {s["title"]: s["cards"] for s in view["sections"]}
        self.exact = {f["ref"]: f for f in view["exact_values"]}
        self.limit = max_categories
        self.periods = [
            {
                "label": card["title"], "start": field(card, "Start date"),
                "end": field(card, "End date"), "used_end": field(card, "End date used"),
                "coverage": field(card, "Coverage"),
            }
            for card in self.sections.get("Comparison periods", ())
        ]
        overview = self.sections.get("Investigation overview", [{}])[0]
        self.units = field(overview, "Units", "not available") if overview else "not available"

    def fact(self, card, name):
        ref = next((f.get("ref") for f in card["fields"] if f["label"] == name), None)
        stored = self.exact.get(ref)
        if stored is None or stored["display"] == "not defined":
            return None
        return {k: stored[k] for k in ("ref", "display", "exact", "source")}

    def create(self, kind, categories, series, method, *, extras=(), reason=None, part=None):
        title, section = SECTIONS[kind]
        if part is not None:
            title += " · " + categories[0]["short"] + " to " + categories[-1]["short"]
        units = "%" if kind == "hypotheses" else self.units
        dates = " · ".join(
            f'{p["label"]} {p["start"]} to {p["end"]} ({p["coverage"].lower()})'
            for p in self.periods
        )
        caption = lint(f"{title} · Units {units}" + (f" · Periods {dates}" if dates else ""))
        chart = {
            "type": kind, "title": lint(title), "section": section, "units": units,
            "periods": self.periods, "categories": categories, "series": series,
            "status": self.view["status"], "method": method, "caption": caption,
            "extras": list(extras), "unavailable": reason, "numbering": self.view["numbering"],
        }
        details = []
        for index, item in enumerate(categories):
            readings = ", ".join(
                s["label"] + " " + (s["values"][index]["display"] if s["values"][index] else "not available")
                for s in series
            )
            marks = (" · " + ", ".join(item["markers"])) if item["markers"] else ""
            details.append(lint(item["label"] + " · " + readings + marks))
        chart["alt"] = lint(
            caption + ". Status " + self.view["status"] + ". " + (reason or (". ".join(details) + "."))
        )
        return chart

    def unavailable(self, kind, reason):
        return self.create(kind, [], [], None, reason="not available · " + lint(reason))

    def stages_ready(self, kind):
        if self.view.get("stage") == "noise_pause":
            return self.unavailable(kind, "The investigation paused at the noise gate.")
        return None

    def comparison(self):
        cards = self.sections.get(SECTIONS["comparison"][1], [])
        if not cards or len(self.periods) != 2:
            return self.unavailable("comparison", "Stored comparison levels are missing.")
        card = cards[0]
        values = [self.fact(card, name) for name in ("Baseline value", "Current value")]
        if any(x is None for x in values):
            return self.unavailable("comparison", "Stored comparison levels are missing.")
        categories = [
            category(p["label"], markers=[p["coverage"]] if p["coverage"] != "Complete" else [])
            for p in self.periods
        ]
        extras = [
            {"label": name, "value": field(card, name, "not available"), "fact": self.fact(card, name)}
            for name in ("Absolute change", "Percentage change", "Percentage base")
        ]
        return self.create("comparison", categories, [series("Value", values)], None, extras=extras)

    def waterfall(self, comparison):
        cards = self.sections.get(SECTIONS["waterfall"][1], [])
        drivers = [c for c in cards if field(c, "Driver reference")]
        if comparison["unavailable"] or not cards or "residual" not in {
            f["label"].lower() for f in cards[0]["fields"]
        }:
            return self.unavailable("waterfall", "Stored endpoints or decomposition are missing.")
        if len(drivers) + 3 > self.limit:
            return self.unavailable("waterfall", "The stored drivers and residual exceed the chart limit.")
        before, after = comparison["series"][0]["values"]
        residual = self.fact(cards[0], "Residual")
        parts = [self.fact(c, "Contribution") for c in drivers] + [residual]
        change = comparison["extras"][0]["fact"]
        if not change or any(p is None for p in parts):
            return self.unavailable("waterfall", "A stored contribution, change or residual is missing.")
        delta = Fraction(change["exact"])
        if (sum((Fraction(p["exact"]) for p in parts), Fraction()) != delta
                or Fraction(after["exact"]) - Fraction(before["exact"]) != delta):
            return self.unavailable("waterfall", "Stored contributions do not reconcile exactly.")
        categories = (
            [category(self.periods[0]["label"], "endpoint")]
            + [category(c.get("chart_label", c["title"]), "driver") for c in drivers]
            + [category("Residual", "residual"), category(self.periods[1]["label"], "endpoint")]
        )
        return self.create("waterfall", categories, [series("Stored amount", [before, *parts, after])],
                           field(cards[0], "Method"), extras=comparison["extras"][:1])

    def segments(self):
        cards = self.sections.get(SECTIONS["segments"][1], [])
        if not cards or "chart_group" not in cards[0]:
            return self.unavailable("segments", "A stored top-segment and other-segment grouping is missing.")
        metadata = cards[0]["chart_group"]
        by_id = {field(c, "Segment reference"): c for c in cards[1:]}
        if any(by_id[sid]["chart_role"] in ("new", "lost") for sid in metadata["others"]):
            return self.unavailable("segments", "The stored All others total includes a new or lost segment.")
        if len(metadata["top"]) + 1 > self.limit:
            return self.unavailable("segments", "A smaller stored aggregate is required for the selected limit.")
        cats, values = [], []
        for sid in metadata["top"]:
            card = by_id[sid]
            kind = card["chart_role"]
            label = card.get("chart_label", card["title"])
            if kind in ("new", "lost"):
                label = kind.capitalize() + " · " + label
            cats.append(category(label, kind))
            values.append(self.fact(card, "Contribution"))
        cats.append(category("All others", "aggregate"))
        values.append(self.fact(cards[0], "All other groups · change"))
        if any(v is None for v in values):
            return self.unavailable("segments", "One or more stored contribution values are missing.")
        return self.create("segments", cats, [series("Contribution", values)], field(cards[0], "Method"))

    def timeline(self):
        cards = self.sections.get(SECTIONS["timeline"][1], [])
        buckets = [c for c in cards if "chart_bucket" in c]
        facts = [self.fact(c, "Bucket total") for c in buckets]
        if not any(facts):
            return [self.unavailable("timeline", "Stored per-bucket amounts are missing.")]
        cats = []
        for card, fact in zip(buckets, facts):
            b = card["chart_bucket"]
            period_matches = [
                i for i, p in enumerate(self.periods) if p["start"] < b["end"] and b["start"] < p["end"]
            ]
            marks = [self.periods[i]["label"] for i in period_matches]
            if b["partial"] or any(self.periods[i]["coverage"] != "Complete" for i in period_matches):
                marks.append("Partial period or bucket")
            if b["zero_days"]:
                marks.append("Zero-filled dates " + ", ".join(b["zero_days"]))
            if b["missing_days"]:
                marks.append("Missing dates " + ", ".join(b["missing_days"]))
            if fact is None:
                marks.append("No stored value")
            if b["event"]:
                marks.append("One-off event")
            item = category(card["title"], "bucket", marks, short=b["start"])
            item["periods"] = period_matches
            cats.append(item)
        return [
            self.create("timeline", cats[i:i + self.limit],
                        [series("Bucket total", facts[i:i + self.limit])],
                        "Shading marks periods A and B. P marks partial, Z zero-filled, M missing, and E a one-off event. Gaps have no plotted value.", part=i)
            for i in range(0, len(cats), self.limit)
        ]

    def hypotheses(self):
        cards = self.sections.get(SECTIONS["hypotheses"][1], [])
        if not cards or not self.fact(cards[0], "Unexplained share") or not self.fact(cards[0], "Combined explained share"):
            return [self.unavailable("hypotheses", "Stored explained and unexplained shares are missing.")]
        cats = [category("FACT · Combined explained"), category("FACT · Unexplained")]
        raw = [None, None]
        credits = [self.fact(cards[0], "Combined explained share"), self.fact(cards[0], "Unexplained share")]
        for card in cards[1:]:
            if not card["title"].startswith(("HYPOTHESIS · ", "FACT · ", "CORRELATION · ")):
                continue
            share = self.fact(card, "Share explained")
            credit = self.fact(card, "Overlap-adjusted credit")
            if not share or not credit:
                return [self.unavailable("hypotheses", "A stored raw or overlap-adjusted share is missing.")]
            cats.append(category(card["title"]))
            raw.append(share)
            credits.append(credit)
        return [
            self.create("hypotheses", cats[i:i + self.limit], [
                series("Raw share", raw[i:i + self.limit]),
                series("Overlap-adjusted credit or unexplained share", credits[i:i + self.limit]),
            ], field(cards[0], "Overlap method"),
               part=i if len(cats) > self.limit else None)
            for i in range(0, len(cats), self.limit)
        ]


def category(label, role="value", markers=(), *, short=None):
    return {
        "label": lint(label), "short": compact(short or label), "role": role,
        "markers": [lint(m) for m in markers],
    }


def series(label, values):
    return {"label": lint(label), "values": values}


def build_charts(view, max_categories=LIMIT):
    """Return explicit availability for each of the five requested figure families."""
    if not 4 <= max_categories <= 12:
        raise ValueError("Chart category limit must be between 4 and 12.")
    b = ChartBuilder(view, max_categories)
    paused = [b.stages_ready(kind) for kind in SECTIONS]
    if paused[0]:
        return paused
    comparison = b.comparison()
    return [comparison, b.waterfall(comparison), b.segments(), *b.timeline(), *b.hypotheses()]
