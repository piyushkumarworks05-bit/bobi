"""One allow-listed export view for HTML, PDF, PPTX, and the redacted audit."""

import re
import unicodedata
from fractions import Fraction

from ..errors import EngineError
from .records import (
    COMPARISON_CHECKS, EXPORT_SCHEMA_VERSION, INVESTIGATION_CHECKS, load_records,
)

CAUSAL = re.compile(r"\b(?:because|caused|due[\s-]+to|proves|the[\s-]+reason)\b", re.I)
STATUS_WORD = re.compile(r"\b(?:VERIFIED|PRELIMINARY|BLOCKED|STALE)\b", re.I)
PRIVATE = re.compile(
    r"\br\d{8,}\b|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)"
    r"|\b[\w-]*(?:customer|client|account|user|member|subscriber|buyer|phone|mobile|email)"
    r"[ _-]*(?:id|number|no|ref)[ _:=#-]+[\w-]+\b",
    re.I,
)
IDENTIFIER = re.compile(
    r"(?:^|[^a-z])(?:id|identifier|customer|client|account|buyer|user|member|subscriber|"
    r"contact|email|phone|mobile|address|person|recipient|username|handle)(?:$|[^a-z])",
    re.I,
)
ROW_ID = re.compile(r"r[0-9]{8,}\Z")
VALUE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,4})?|[+-]?\d+/\d+")
TOKEN = re.compile(r"[a-zA-Z0-9_.:+-]{1,128}\Z")
PASSING = {"PASS", "NOT_APPLICABLE"}
REPORT_STATUS = {
    "VERIFIED": "All applicable stored checks passed. The source review has no open findings.",
    "PRELIMINARY": "Review the open findings, gate decisions and unfinished checks before sharing.",
    "BLOCKED": "A verification gate failed. See the checklist.",
    "STALE": "Draft only. The investigation no longer matches its current dependencies.",
}


def lint(text):
    if CAUSAL.search(unicodedata.normalize("NFKC", text)):
        raise EngineError("Export text failed the causal-language check.")
    return text


def quoted(value, *, limit=224, word_limit=64):
    if not isinstance(value, str):
        raise EngineError("A stored text value has an invalid type.")
    # Normalize compatibility characters before detecting redactions. Preserve Unicode
    # graphemes and joining characters, while dropping direction overrides and controls.
    text = unicodedata.normalize("NFKC", value[: limit * 4])
    text = "".join(
        c for c in text if c in "\u200c\u200d" or not unicodedata.category(c).startswith("C")
        or c in "\n\r\t"
    )
    text = " ".join(text.split())
    text = PRIVATE.sub("[private value]", text)
    text = STATUS_WORD.sub("[status word]", text)
    text = CAUSAL.sub("[word omitted]", text)
    if word_limit is not None:
        text = re.sub(rf"\S{{{word_limit + 1},}}", lambda match: match[0][:word_limit] + "…", text)
    if len(text) > limit or len(value) > limit * 4:
        text = text[:limit].rstrip() + "…"
    return lint("“" + text + "”")


def token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value) or ROW_ID.fullmatch(value):
        raise EngineError("A stored export reference is invalid.")
    return lint(value)


def state(value):
    return {True: "Yes", False: "No", None: "not available"}[value]


def format_number(value, style):
    """Format only. The exact representation remains available without rounding."""
    if value is None:
        return "not defined", None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise EngineError("A stored figure has an invalid type.")
    exact = str(value)
    if exact.casefold() in {"nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}:
        return "not defined", exact
    if len(exact) > 512 or not VALUE.fullmatch(exact):
        raise EngineError("A stored figure has an invalid representation.")
    try:
        amount = Fraction(exact)
        if abs(amount) > 10**90:
            raise ValueError
    except (ValueError, ZeroDivisionError) as exc:
        raise EngineError("A stored figure cannot be formatted safely.") from exc
    whole, remainder = divmod(abs(amount.numerator) * 100, amount.denominator)
    if remainder * 2 >= amount.denominator:
        whole += 1
    if whole == 0 and amount:
        return ("−" if amount < 0 else "") + "<0.01", exact
    digits, decimals = divmod(whole, 100)
    integer = str(digits)
    if style == "indian" and len(integer) > 3:
        lead = integer[:-3]
        integer = ",".join(
            [lead[:len(lead) % 2]] * (len(lead) % 2)
            + [lead[i:i + 2] for i in range(len(lead) % 2, len(lead), 2)]
            + [integer[-3:]]
        )
    elif style == "international":
        integer = f"{digits:,}"
    decimal = f".{decimals:02d}".rstrip("0") if decimals else ""
    return ("−" if amount < 0 else "") + integer + decimal, exact


class View:
    def __init__(self, style):
        self.style = style
        self.sections = []
        self.exact = []
        self.trace = []
        self.section = self.card = None

    def section_at(self, title, note=None):
        self.section = {"title": lint(title), "note": lint(note) if note else None, "cards": []}
        self.sections.append(self.section)

    def card_at(self, title):
        self.card = {"title": lint(title), "fields": []}
        self.section["cards"].append(self.card)

    def put(self, label, text):
        self.card["fields"].append({"label": lint(label), "value": lint(text)})

    def missing(self):
        self.card_at("Section not available")
        self.put("Availability", "not available in the stored investigation")

    def num(self, label, value, path, *, percent=False, base=None):
        display, exact = format_number(value, self.style)
        if value is not None:
            fact_id = f"F{len(self.exact) + 1}"
            if exact is not None and display != "not defined" and percent:
                display += "%"
            self.exact.append({
                "ref": fact_id, "label": lint(label), "heading": self.card["title"],
                "display": display, "exact": exact, "source": lint(path),
            })
        else:
            fact_id = None
        self.card["fields"].append({
            "label": lint(label), "value": lint(display), "ref": fact_id,
            "base": lint(base) if base else None,
        })

    def counts(self, item, path, fields):
        for key, label in fields.items():
            if key in item:
                self.num(label, item[key], path + "." + key)

    def ids(self, title, value):
        if not self.include_ids:
            return
        flat = [rid for item in value for rid in (item if isinstance(item, list) else [item])]
        if any(not isinstance(r, str) or not ROW_ID.fullmatch(r) for r in flat):
            raise EngineError("Stored row lineage contains an invalid row ID.")
        if flat:
            self.trace.append({"label": lint(title), "row_ids": list(dict.fromkeys(flat))})


def _safe_group(columns, dimension):
    if not dimension:
        return False
    for ref in dimension:
        name = columns.get(ref.split(".", 1)[-1])
        if not name or name.strip().lower() == "name" or IDENTIFIER.search(re.sub(r"([a-z])([A-Z])", r"\1 \2", name)):
            return True
    return False


def _members(key, private, *, full=False):
    if private:
        return "Group label withheld for privacy"
    return " / ".join(
        "not available" if v is None else
        quoted(v, limit=1000, word_limit=None) if full else quoted(v, limit=95)
        for v in key
    )


def _status(r, q, checks, findings, stale):
    if stale:
        return "STALE"
    if (
        r["stage"] in {"blocked", "quality_blocked"}
        or q["status"] == "blocked"
        or any(c["status"] == "FAIL" for c in checks)
    ):
        return "BLOCKED"
    actual = {
        origin: {c["check"] for c in checks if c["origin"] == origin}
        for origin in ("Stored comparison", "Stored investigation")
    }
    if r["plan"].get("quantity_metric") and (
        not r["step_results"].get("decompose", {}).get("quantity_unavailable")
        and "exact_product_attribution" not in actual["Stored investigation"]
    ):
        return "PRELIMINARY"
    if (
        r["stage"] != "completed"
        or q["status"] != "verified"
        or r["preliminary"]
        or findings
        or r["open_findings"]
        or any(d["override"] for d in r["review_decisions"])
        or any(c["status"] not in PASSING for c in checks)
        or not COMPARISON_CHECKS <= actual["Stored comparison"]
        or not INVESTIGATION_CHECKS <= actual["Stored investigation"]
    ):
        return "PRELIMINARY"
    return "VERIFIED"


def _overview(v, r, q, metric):
    v.section_at("Investigation overview")
    v.card_at("Question and confirmed definition")
    v.put("Question", quoted(q["question"], limit=560))
    v.put("Metric", quoted(metric["spec"]["name"]))
    v.put("Definition", quoted(metric["spec"]["definition"], limit=560))
    v.put("Definition ID", token(metric["id"]))
    v.put("Units", quoted(q["interpretations"]["units_statement"], limit=400))
    spec = metric["spec"]
    currency = spec["conversion"]["target_currency"] if spec.get("conversion") else spec["currency"]
    v.put("Currency", quoted(currency) if currency else "not available")
    if spec.get("conversion"):
        conversion = spec["conversion"]
        v.put("Source currency", quoted(conversion["source_currency"]))
        v.num("Approved conversion rate", conversion["rate"], "comparison.metric.conversion.rate")
        v.put("Rate date", token(conversion["rate_date"]))
    v.put("Event-period rule", quoted(q["interpretations"]["event_policy"], limit=320))
    timezone = r["comparison"]["timezone"]
    v.put("Timezone", quoted(timezone) if timezone else "not available")
    v.section_at("Comparison periods", "Start dates are inclusive. End dates are exclusive.")
    completeness = q["interpretations"]["periods_complete"]
    for i, period in enumerate(r["comparison"]["periods"]):
        v.card_at(quoted(period["label"]))
        v.put("Start date", token(period["start"]))
        v.put("End date", token(period["end"]))
        v.put("End date used", token(q["interpretations"]["periods"][i]["used_end"]))
        v.put("Coverage", "Complete" if completeness[i] else "Incomplete")


def _change(v, steps, comparison):
    v.section_at("Change and daily variation")
    levels = steps.get("define")
    if not levels or "before" not in levels:
        v.missing()
        return None
    v.card_at("FACT · Stored period change")
    bounded = comparison[0]
    v.num("Baseline value", levels["before"], "investigation.define.before")
    v.num("Current value", levels["after"], "investigation.define.after")
    v.num("Absolute change", levels["change"], "investigation.define.change")
    base = "Baseline value " + format_number(bounded["base"], v.style)[0]
    if bounded["small_base"]:
        base += " · very small base"
    v.num("Percentage change", levels["change_pct"], "investigation.define.change_pct",
          percent=True, base=base)
    v.num("Percentage base", bounded["base"], "comparison.base")
    v.ids("Period comparison", levels["row_ids"])
    root = "investigation.define.noise"
    n = levels["noise"]
    v.card_at("Daily-variation check")
    v.put("Method", quoted(n["method"]))
    v.put("Verdict", quoted(n["verdict"].replace("_", " ")))
    v.put("Basis", quoted(n["verdict_basis"]))
    chosen = n.get("seasonally_adjusted_welch")
    reason = (chosen or n).get("reason")
    if reason:
        v.put("Test limitation", quoted(reason))
    if chosen:
        root += ".seasonally_adjusted_welch"
    v.counts(chosen or n, root, {
        "statistic": "Welch t statistic", "degrees_of_freedom": "Degrees of freedom",
        "p_value_two_sided": "Two-sided p-value",
    })
    for key, label in (("zero_filled_days", "Days represented as zero"),
                       ("unknown_value_days", "Days with unknown totals")):
        for period, dates in n[key].items():
            if dates:
                v.put(label + " · " + token(period), ", ".join(token(date) for date in dates))
    if n.get("seasonally_adjusted_change") is not None:
        v.num("Seasonally adjusted change", n["seasonally_adjusted_change"],
              "investigation.define.noise.seasonally_adjusted_change")
    return format_number(levels["change"], v.style)[0]


def _drivers(v, steps, base, private_product):
    v.section_at("Driver decomposition")
    d = steps.get("decompose")
    if not d:
        v.missing()
        return
    v.card_at("FACT · Decomposition method")
    v.put("Method", quoted(d["method"]))
    v.num("Residual", d["residual"], "investigation.decompose.residual")
    v.put("Residual type", quoted(d["residual_kind"].replace("_", " ")))
    if d["quantity_unavailable"]:
        v.put("Quantity-based decomposition", "not available")
    if d["mix_definition"]:
        v.put("Mix definition", quoted(d["mix_definition"]))
    for i, driver in enumerate(d["drivers"]):
        path = f"investigation.decompose.drivers.{i}"
        v.card_at(quoted(driver["label"]))
        v.card["chart_label"] = quoted(driver["label"], limit=1000, word_limit=None)
        v.put("Driver reference", token(driver["id"]))
        v.num("Contribution", driver["contribution"], path + ".contribution")
        v.num("Share of net change", driver["share_pct"], path + ".share_pct",
              percent=True, base="Net change " + base if base else None)
    for i, product in enumerate(d.get("product_attribution", [])):
        path = f"investigation.decompose.product_attribution.{i}"
        key = product["product"]
        v.card_at("Product · " + _members(key if isinstance(key, list) else [key], private_product))
        v.put("Presence", quoted(product["kind"]))
        v.counts(product, path, {"change": "Change", "units_a": "Baseline units",
                                "units_b": "Current units"})
        for component, value in product["components"].items():
            v.num(token(component).capitalize(), value, path + ".components." + token(component))
    v.ids("Driver decomposition", d["row_ids"])


def _segments(v, steps, private, base):
    v.section_at("Segment contributions")
    d = steps.get("decompose")
    if not d or not d["segments"]:
        v.missing()
        return
    loc = steps.get("locate", {}).get("segments")
    v.card_at("FACT · Segment method")
    v.put("Method", quoted(d["segment_method"]))
    if loc:
        v.put("Concentration basis", quoted(loc["basis"]))
        for key, value in loc["concentration"].items():
            group = token(key)
            v.num("Top " + group + " share of gross movement", value,
                  "investigation.locate.segments.concentration." + group, percent=True,
                  base="Gross absolute segment movement. Numeric base not stored.")
        v.num("All other groups · change", loc["all_others"]["change"],
              "investigation.locate.segments.all_others.change")
        v.card["chart_group"] = {
            "top": [token(s["id"]) for s in loc["top"]],
            "others": [token(s) for s in loc["all_others"]["segment_ids"]],
        }
    else:
        v.put("Concentration", "not available")
    # Keep the more readable stored ranking, then include remaining new/lost/matched rows.
    indexed = {s["id"]: (i, s) for i, s in enumerate(d["segments"])}
    ranked = [s["id"] for s in loc["top"]] if loc else []
    for sid in dict.fromkeys(ranked + list(indexed)):
        i, segment = indexed[sid]
        path = f"investigation.decompose.segments.{i}"
        v.card_at(_members(segment["key"], private))
        v.card["chart_label"] = _members(segment["key"], private, full=True)
        v.card["chart_role"] = token(segment["kind"])
        v.put("Segment reference", token(sid))
        v.put("Presence", quoted(segment["kind"]))
        v.counts(segment, path, {
            "before": "Baseline value", "after": "Current value", "change": "Contribution",
            "rows_a": "Baseline rows", "rows_b": "Current rows",
        })
        v.num("Share of net change", segment["share_pct"], path + ".share_pct", percent=True,
              base="Net change " + base if base else None)
        if segment["low_confidence"]:
            v.put("Confidence", "Low confidence · small segment")
        v.ids("Segment " + token(sid), segment["row_ids"])


def _timing(v, steps):
    v.section_at("Timing and one-off events")
    timing = steps.get("locate", {}).get("timing")
    if not timing:
        v.missing()
        return
    point = timing["point"]
    v.card_at("CORRELATION · Timing pattern")
    v.put("Timezone", quoted(timing["timezone"]))
    v.put("Timing verdict", quoted(point["status"]))
    if point.get("start"):
        v.put("Candidate shift start", token(point["start"]))
        v.put("Method", quoted(point["method"]))
        v.num("Candidate shift per bucket", point["size_per_bucket"],
              "investigation.locate.timing.point.size_per_bucket")
    if point.get("reason"):
        v.put("Limit", quoted(point["reason"]))
    for i, item in enumerate(timing["one_offs"]):
        v.card_at("FACT · Stored one-off test")
        v.put("Event type", quoted(item["kind"].replace("_", " ")))
        v.put("Event reference", f"event-{i}")
        if item["kind"] == "isolated_bucket":
            v.put("Bucket start", token(item["key"]))
            v.num("Bucket value", item["value"], f"investigation.locate.timing.one_offs.{i}.value")
        # No single-transaction raw cell value or identifier in a presentation.
        v.num("Change with event omitted", item["change_without"],
              f"investigation.locate.timing.one_offs.{i}.change_without")
        v.ids("One-off test", item["row_ids"])
    def dates(group):
        return {d for days in group.values() for d in days}

    noise = steps.get("define", {}).get("noise", {})
    zero_days = dates(noise.get("zero_filled_days", {}))
    unknown_days = dates(noise.get("unknown_value_days", {}))
    one_offs = [event["key"] for event in timing["one_offs"] if event["kind"] == "isolated_bucket"]
    for i, bucket in enumerate(timing["buckets"]):
        v.card_at(token(bucket["start"]) + " to " + token(bucket["end"]))
        start, end = bucket["start"], bucket["end"]
        v.card["chart_bucket"] = {
            "start": token(start), "end": token(end),
            "partial": bucket["partial"],
            "zero_days": [token(d) for d in sorted(zero_days) if start <= d < end],
            "missing_days": [token(d) for d in sorted(unknown_days) if start <= d < end],
            "event": any(start <= date < end for date in one_offs),
        }
        v.put("Coverage", "Partial bucket" if bucket["partial"] else "Whole bucket")
        v.num("Bucket total", bucket["value"], f"investigation.locate.timing.buckets.{i}.value")


def _quality(v, r, steps, current, baseline):
    v.section_at("Data-quality findings and answer scenarios",
                 "Scenario amounts are stored previews of possible answers.")
    quality = steps.get("data_quality")
    recorded = (quality or {}).get("findings", [])
    by_id = {f["id"]: i for i, f in enumerate(recorded)}
    open_ids = {f["id"] for f in current}
    snapshots = {f["id"]: f for f in r["open_findings"] + current + recorded}
    if not snapshots:
        v.card_at("Source review")
        v.put("Availability", "No open finding is recorded in the current review.")
    for key, row in snapshots.items():
        v.card_at("Finding · " + token(key))
        v.put("Question", quoted(row["question"], limit=440))
        v.put("Review state", "Open in current review" if key in open_ids else "Open at investigation")
        v.put("Check", quoted(row.get("check", "review_not_run").replace("_", " ")))
        if key not in by_id or not recorded[by_id[key]]["answers"]:
            v.put("Answer effects", "not available")
        else:
            for i, option in enumerate(recorded[by_id[key]]["answers"]):
                v.put("Possible answer", quoted(option["label"]))
                p = f"investigation.data_quality.findings.{by_id[key]}.answers.{i}"
                v.num("Change if answered", option["change_if_answered"], p + ".change_if_answered")
                v.num("Difference from observed change", option["difference_from_observed"],
                      p + ".difference_from_observed")
                v.num("Share of observed change removed", option["observed_change_removed_pct"],
                      p + ".observed_change_removed_pct", percent=True, base=baseline)
                if option["reason"]:
                    v.put("Limit", quoted(option["reason"]))
        v.ids("Finding " + token(key), row.get("row_ids", []))
    if not quality:
        v.card_at("Diagnostic checks")
        v.put("Availability", "not available")
    else:
        v.card_at("FACT · Stored source diagnostics")
        checks = quality["deterministic_checks"]
        for key, label in (
            ("duplicate_spike", "Duplicate spike"), ("row_count_shift", "Row count shift"),
            ("null_rate_shift", "Null rate shift"), ("mixed_units", "Mixed units"),
            ("date_format_or_offset_shift", "Date format or offset shift"),
        ):
            v.put(label, state(checks[key]))
        v.counts(checks, "investigation.data_quality.deterministic_checks", {
            "change_without_exact_duplicates": "Change without exact duplicates",
            "undated_amount": "Undated amount",
        })
        if checks["missing_buckets"]:
            v.put("Missing dates", ", ".join(token(x) for x in checks["missing_buckets"]))


def _hypotheses(v, r, steps, change):
    base = "Absolute size of net change. Stored signed change " + change if change else None
    v.section_at("Reviewer annotations", "These statements are reviewer-reported.")
    if not r["annotations"]:
        v.missing()
    for note in r["annotations"]:
        v.card_at("Reviewer-reported · " + quoted(note["event_type"]))
        v.put("Annotation reference", token(note["id"]))
        v.put("Start date", token(note["start"]))
        v.put("End date", token(note["end"]))
        for key in ("scope", "source", "note"):
            if note[key]:
                v.put(key.capitalize(), quoted(note[key], limit=440))

    v.section_at("Ranked hypotheses and unexplained share")
    hypotheses = steps.get("hypotheses")
    if not hypotheses:
        v.missing()
        return
    root = "investigation.hypotheses"
    v.card_at("FACT · Stored overlap accounting")
    v.num("Unexplained share", hypotheses["unexplained_pct"], root + ".unexplained_pct",
          percent=True, base=base)
    v.num("Combined explained share", hypotheses["combined_explained_pct"],
          root + ".combined_explained_pct", percent=True, base=base)
    v.put("Overlap method", quoted(hypotheses["overlap_method"]))
    if not hypotheses["ranked"]:
        v.put("Ranked hypotheses", "not available")
    for i, row in enumerate(hypotheses["ranked"]):
        p = f"{root}.ranked.{i}"
        v.card_at("HYPOTHESIS · " + token(row["id"]))
        v.put("Test", quoted(row["test"].replace("_", " ")))
        v.put("Support level", quoted(row["support"]))
        evidence = row["evidence_for"]
        v.num("Evidence for · observed movement", evidence["observed_change_or_shift"],
              p + ".evidence_for.observed_change_or_shift")
        v.put("Evidence for · direction matches", state(evidence["direction_matches"]))
        v.put("Evidence for · supports net change", state(evidence["supports_net_change"]))
        v.put("Evidence for · reviewer event aligned", state(evidence["reported_event_aligned"]))
        evidence = row["evidence_against"]
        v.num("Evidence against · opposing change", evidence["opposing_change"],
              p + ".evidence_against.opposing_change")
        v.num("Evidence against · retained rank fraction", evidence["held_rank_fraction"],
              p + ".evidence_against.held_rank_fraction", base="Stored bootstrap replicates")
        v.put("Evidence against · limitations", quoted(evidence["limits"]))
        for check in evidence["contrary_or_unavailable_checks"]:
            v.put("Evidence against · check", quoted(check.replace("_", " ")))
        v.num("Share explained", row["share_pct"], p + ".share_pct", percent=True, base=base)
        v.num("Overlap-adjusted credit", row["unique_credit_pct"], p + ".unique_credit_pct",
              percent=True, base=base)
        robustness = row["robustness"]
        v.put("Robustness", quoted(robustness["label"]))
        for key, result in robustness["checks"].items():
            v.put("Robustness check · " + quoted(key.replace("_", " ")), state(result))
        v.counts(robustness, p + ".robustness", {"replicates": "Bootstrap replicates"})
        if row["annotation"]:
            v.put("Reviewer-reported annotation reference", token(row["annotation"]))
        v.ids("Hypothesis " + token(row["id"]), row["row_ids"])


def _checklist(v, checks, r, q, stale, replay_id, audit):
    v.section_at("Verification checklist and limitations")
    v.card_at("Stored verification checks")
    if not checks:
        v.put("Checks", "not available")
    for item in checks:
        status = item["status"]
        if status not in PASSING | {"FAIL", "NOT_RUN"}:
            status = "UNRECOGNIZED"
        name = item["origin"] + " · " + token(item["check"]).replace("_", " ")
        v.put(name, status)
        if status == "FAIL":
            evidence = item.get("evidence", {})
            for key in ("error", "message", "question", "reason"):
                if isinstance(evidence.get(key), str):
                    v.put("Failed check detail", quoted(evidence[key], limit=420))
    if r["stage"] in ("blocked", "quality_blocked") and not any(
        x["status"] == "FAIL" for x in checks
    ):
        v.put("Investigation gate", "FAIL · Check detail not available")
    if q["status"] == "blocked" and not any(
        x["origin"] == "Stored comparison" and x["status"] == "FAIL" for x in checks
    ):
        v.put("Comparison gate", "FAIL · Check detail not available")
    v.card_at("Availability and limits")
    for reason in stale:
        v.put("Freshness", reason)
    limitations = r["step_results"].get("present", {}).get("limitations")
    if not limitations:
        v.put("Recorded limitations", "not available")
    for line in limitations or []:
        v.put("Recorded limitation", quoted(line, limit=400))
    for d in r["review_decisions"]:
        if d["override"]:
            v.put("Reviewer gate decision", "Override recorded for " + token(d["step"]) + ".")
    v.section_at("Query and version trail")
    v.card_at("Audit references")
    v.put("Investigation ID", token(r["id"]))
    v.put("Comparison query ID", token(q["id"]))
    if replay_id:
        v.put("Comparison replay ID", token(replay_id))
    for ds, version in r["versions"].items():
        v.put("Data version · " + token(ds), token(version))
    for definition in q["definition_ids"]:
        v.put("Confirmed definition ID", token(definition))
    for event in audit:
        v.card_at("Audit event · " + token(event["event"]).replace("_", " "))
        v.put("Event ID", token(event["id"]))
        v.put("Recorded at", quoted(event["at"]))
        v.put("Reviewer", quoted(event["actor"]))
        v.put("Data version", token(event["version"]))


def build_view(engine, investigation_id, style="international", include_ids=False):
    if style not in ("international", "indian"):
        raise EngineError("Choose international or Indian numbering.")
    try:
        (
            r, q, metric, checks, findings, stale, replay_id, audit, columns, comparison
        ) = load_records(engine, investigation_id)
        result = View(style)
        result.include_ids = include_ids
        steps = r["step_results"]
        _overview(result, r, q, metric)
        base = _change(result, steps, comparison)
        measure = r["plan"].get("product_dimension") or (
            r["plan"]["dimensions"][0] if len(r["plan"]["dimensions"]) == 1 else None
        )
        _drivers(result, steps, base, _safe_group(columns, [measure] if measure else []))
        _segments(result, steps, _safe_group(columns, r["plan"]["dimensions"]), base)
        _timing(result, steps)
        _quality(result, r, steps, findings, "Net change " + base if base else None)
        _hypotheses(result, r, steps, base)
        _checklist(result, checks, r, q, stale, replay_id, audit)
        status = _status(r, q, checks, findings, stale)
        return {
            "export_schema_version": EXPORT_SCHEMA_VERSION,
            "status": lint(status), "status_detail": lint(REPORT_STATUS[status]),
            "investigation_id": token(r["id"]),
            "comparison_query_id": token(q["id"]),
            "numbering": style,
            "sections": result.sections, "exact_values": result.exact,
            "row_id_appendix": result.trace if include_ids else None,
            "stage": token(r["stage"]),
            "provenance": {
                "query_id": token(q["id"]),
                "replay_id": token(replay_id) if replay_id else None,
                "data_versions": [token(value) for value in r["versions"].values()],
                "open_findings": list(dict.fromkeys(
                    token(item["id"]) for item in r["open_findings"] + findings
                )),
            },
        }
    except (KeyError, IndexError, TypeError) as exc:
        raise EngineError("Required stored export data is missing or incompatible.") from exc
