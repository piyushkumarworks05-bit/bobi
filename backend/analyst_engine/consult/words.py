"""Plain-language findings for a founder.

Every sentence is a template filled with verified numbers. There is no model in this file. Each
finding lists the exact figures it uses (``facts``), and a claim checker refuses any sentence that
contains a number that is not one of those figures. Options are suggestions to look into, labelled
as such, each with the evidence behind it. Nothing here tells the reader what to do.
"""

from __future__ import annotations

import re
from fractions import Fraction

from .format import day_label, number_text, money, percent

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
OPTION_LABEL = "Option to consider (not a verified fact)"


def tokens(text):
    return {t.rstrip(",.").replace(",", "") for t in NUMBER.findall(text or "")}


def check_claim(text, facts):
    """True only when every number in ``text`` comes from ``facts``."""
    allowed = set()
    for value in facts.values():
        allowed |= tokens(str(value))
    return tokens(text) <= allowed


class Writer:
    def __init__(self, context, mapping):
        self.currency = context.get("currency", "")
        self.style = context.get("number_style", "international")
        self.kind = mapping.get("measure_kind", "money")
        self.label = (mapping.get("measure_label") or "total").strip()
        self.business = (context.get("business_name") or "").strip()

    def amount(self, value):
        value = Fraction(value)
        places = 0 if abs(value) >= 1000 else 2
        if self.kind == "money":
            return money(value, self.currency, places, self.style)
        return number_text(value, places, self.style)

    def count(self, n):
        return number_text(n, 0, self.style)

    def pct(self, value):
        return percent(abs(Fraction(value)))

    def possessive(self):
        if not self.business:
            return "Your"
        return f"{self.business}'" if self.business.endswith("s") else f"{self.business}'s"


def finding(fid, title, text, facts, refs, options=()):
    return {
        "id": fid,
        "title": title,
        "text": text,
        "facts": facts,
        "refs": list(refs),
        "options": [{"label": OPTION_LABEL, "text": t, "evidence": list(ev)} for t, ev in options],
    }


def compose(context, mapping, result, dimension_names):
    w = Writer(context, mapping)
    out = []
    span, change = result["span"], result["change"]
    label = w.label

    # 1. headline
    facts = {"total": w.amount(result["total"]), "rows": w.count(result["rows_used"])}
    if span:
        facts.update(start=day_label(span["start"]), end=day_label(span["end"]))
        text = (
            f"{w.possessive()} {label} came to {facts['total']} from {facts['start']} to "
            f"{facts['end']}, across {facts['rows']} records."
        )
    else:
        text = f"{w.possessive()} {label} came to {facts['total']} across {facts['rows']} records."
    out.append(finding("headline", "The short version", text, facts, ["kpi:total"]))

    # 2. latest versus previous period
    if change:
        cur, prev = change["current"], change["previous"]
        up = change["delta"] >= 0
        facts = {
            "cur_label": cur["label"],
            "prev_label": prev["label"],
            "cur": w.amount(cur["total"]),
            "prev": w.amount(prev["total"]),
            "delta": w.amount(abs(change["delta"])),
        }
        if change["delta"] == 0:
            facts.pop("delta")
            tail = ""
        elif change["pct"] is None:
            tail = "up from zero"
        else:
            facts["pct"] = w.pct(change["pct"])
            tail = f"{'up' if up else 'down'} {facts['delta']} ({facts['pct']})"
        if change["delta"] == 0:
            text = (
                f"In {facts['cur_label']}, {label} was {facts['cur']}, the same as in "
                f"{facts['prev_label']}."
            )
        elif change["pct"] is None:
            text = (
                f"In {facts['cur_label']}, {label} was {facts['cur']}, {tail} in "
                f"{facts['prev_label']}."
            )
        else:
            text = (
                f"In {facts['cur_label']}, {label} was {facts['cur']}: {tail} from "
                f"{facts['prev_label']} ({facts['prev']})."
            )
        out.append(finding("latest", "Latest period", text, facts, ["kpi:latest", "kpi:change"]))
        out.extend(_movers(w, change, dimension_names, label))
        if result["price_volume"] and change["delta"] != 0:
            out.append(_price_volume(w, result["price_volume"], change, label))
    elif span:
        partial = [p for p in result["periods"] if not p["complete"]]
        facts = {"gran": result["granularity"]}
        text = (
            "There are not yet two complete "
            f"{result['granularity']}s of data, so no before-and-after comparison is made."
        )
        if partial:
            facts["partial"] = partial[-1]["label"]
            facts["cov"] = percent(
                Fraction(partial[-1]["coverage"]).limit_denominator(1000) * 100, 0
            )
            text += (
                f" The latest period ({facts['partial']}) is only {facts['cov']} covered, "
                "so it is left out of comparisons."
            )
        out.append(
            finding("no_change", "Comparison not possible", text, facts, ["period:coverage"])
        )

    # 3. best and weakest
    complete = [p for p in result["periods"] if p["complete"]]
    if len(complete) >= 3:
        best = max(complete, key=lambda p: p["total"])
        worst = min(complete, key=lambda p: p["total"])
        if best is not worst:
            facts = {
                "best": best["label"],
                "best_total": w.amount(best["total"]),
                "worst": worst["label"],
                "worst_total": w.amount(worst["total"]),
            }
            text = (
                f"The strongest {result['granularity']} was {facts['best']} ({facts['best_total']}); "
                f"the weakest was {facts['worst']} ({facts['worst_total']})."
            )
            out.append(finding("range", "Best and weakest", text, facts, ["kpi:best", "kpi:worst"]))

    out.extend(_deeper(w, result, label))
    out.extend(_concentration(w, result, dimension_names, label))
    note = _data_notes(w, result)
    if note:
        out.append(note)
    return _checked(out)


def _deeper(w, result, label):
    deeper = result.get("deeper") or {}
    gran = result["granularity"]
    out = []
    t = deeper.get("trend")
    if t:
        if t["steady"]:
            rising = t["slope"] > 0
            facts = {
                "n": w.count(t["periods_used"]),
                "slope": w.amount(abs(t["slope"])),
                "next": t["next_label"],
                "forecast": w.amount(t["forecast"]),
            }
            text = (
                f"Over the last {facts['n']} complete {gran}s, {label} has been "
                f"{'rising' if rising else 'falling'} by about {facts['slope']} a {gran} on average. "
                f"If that pattern simply continued, {facts['next']} would come to about {facts['forecast']}"
            )
            if t["low"] is not None:
                facts.update(low=w.amount(t["low"]), high=w.amount(t["high"]))
                facts["level"] = "95%"
                text += f", with a {facts['level']} range of {facts['low']} to {facts['high']}"
            text += ". This is an estimate from a straight line, not a fact."
            options = [
                (
                    "Check this estimate against what you already know (orders on hand, season, "
                    "planned changes) before relying on it.",
                    ["trend:forecast"],
                )
            ]
            out.append(finding("trend", "Where it may be heading", text, facts, ["trend"], options))
        else:
            facts = {"n": w.count(t["periods_used"])}
            text = (
                f"Over the last {facts['n']} complete {gran}s, {label} moves up and down without a "
                "steady direction, so no forecast is given."
            )
            out.append(finding("trend", "No steady trend", text, facts, ["trend"]))
    u = deeper.get("unusual")
    if u:
        facts = {
            "label": u["label"],
            "delta": w.amount(abs(u["latest"])),
            "k": w.count(u["earlier_count"]),
            "biggest": w.amount(u["biggest_earlier"]),
        }
        move = "rise" if u["latest"] > 0 else "fall" if u["latest"] < 0 else "change"
        if u["larger_than_any"]:
            text = (
                f"The {move} of {facts['delta']} in {facts['label']} is larger than every one of the "
                f"{facts['k']} earlier {gran}-to-{gran} changes in this data (the biggest was {facts['biggest']})."
            )
            options = [
                (
                    f"A {move} this large is worth looking into: what was different in that {gran}?",
                    ["unusual:latest"],
                )
            ]
        else:
            text = (
                f"The {move} of {facts['delta']} in {facts['label']} is within the range of the "
                f"{facts['k']} earlier {gran}-to-{gran} changes (the biggest was {facts['biggest']})."
            )
            options = []
        out.append(finding("unusual", "Is this change unusual?", text, facts, ["unusual"], options))
    c = deeper.get("customers")
    if c and c["enough"]:
        facts = {
            "n": w.count(c["customers"]),
            "repeat": w.count(c["repeat"]),
            "rate": w.pct(c["repeat_pct"]),
        }
        text = (
            f"{facts['n']} customers appear in the data; {facts['repeat']} of them ({facts['rate']}) "
            "bought more than once."
        )
        if c["without_key"]:
            facts["nokey"] = w.count(c["without_key"])
            text += f" {facts['nokey']} records had no customer and are not part of this view."
        out.append(finding("repeat", "Repeat customers", text, facts, ["customers"]))
        if c["cohort_customers"]:
            facts = {
                "kept": w.count(c["cohort_kept"]),
                "size": w.count(c["cohort_customers"]),
                "pct": w.pct(c["cohort_kept_pct"]),
            }
            text = (
                f"Of {facts['size']} customers whose first order in this data fell in a complete {gran} "
                f"followed by another complete {gran}, {facts['kept']} ({facts['pct']}) ordered again in the "
                f"following {gran}. 'First order' means first in this data: customers from before it starts "
                "count as new."
            )
            options = [
                (
                    "Look at what happens between the first and second order for customers who did "
                    "not come back.",
                    ["customers:retention"],
                )
            ]
            out.append(
                finding(
                    "retention", "Do new customers come back?", text, facts, ["customers"], options
                )
            )
        if c["top1_pct"] is not None:
            facts = {"top1": w.pct(c["top1_pct"]), "top5": w.pct(c["top5_pct"])}
            text = (
                f"The biggest customer accounts for {facts['top1']} of {label} and the five biggest for "
                f"{facts['top5']}. Customers are not named in reports."
            )
            out.append(
                finding(
                    "customer_concentration",
                    "Dependence on a few customers",
                    text,
                    facts,
                    ["customers"],
                )
            )
    elif c and not c["enough"]:
        facts = {"n": w.count(c["customers"]), "min": w.count(5)}
        text = (
            f"Only {facts['n']} customers could be identified, fewer than {facts['min']}, so no repeat-buying "
            "analysis is shown."
        )
        out.append(
            finding("customers_few", "Too few customers to analyse", text, facts, ["customers"])
        )
    return out


def _movers(w, change, dimension_names, label):
    findings = []
    delta = change["delta"]
    word_up, word_down = ("rose", "fell")
    for seg in change["by_segment"]:
        name = seg["dimension"]
        moves = [m for m in seg["values"] if m["delta"] != 0]
        if not moves or delta == 0:
            continue
        lead = moves[0]
        share = lead["share_of_change_pct"]
        if share is None or abs(share) < 30:
            continue
        facts = {
            "dim": name,
            "value": lead["value"],
            "move": w.amount(abs(lead["delta"])),
            "prev_label": change["previous"]["label"],
            "cur_label": change["current"]["label"],
            "share": w.pct(share),
        }
        verb = word_up if lead["delta"] > 0 else word_down
        lead_in = "Most" if abs(share) >= 50 else "A large part"
        dim = name.lower()
        text = (
            f"{lead_in} of the {'rise' if delta > 0 else 'drop'} sits in {dim}: {lead['value']} "
            f"{verb} by {facts['move']}, which is {facts['share']} of the total change."
        )
        if abs(share) > 150 and len(moves) > 1:
            other = next((m for m in moves[1:] if (m["delta"] > 0) != (lead["delta"] > 0)), None)
            if other:
                facts["other"] = other["value"]
                facts["other_move"] = w.amount(abs(other["delta"]))
                text += (
                    f" Moves in {dim} partly offset each other: {other['value']} went the other "
                    f"way by {facts['other_move']}."
                )
        if lead["new"]:
            text += f" {lead['value']} had no {label} in {facts['prev_label']}."
        if lead["gone"]:
            text += f" {lead['value']} had no {label} in {facts['cur_label']}."
        if lead["delta"] < 0:
            option = (
                f"Look into what changed for {lead['value']} between {facts['prev_label']} and "
                f"{facts['cur_label']}, for example prices, stock, marketing or a lost customer.",
                [f"{name}:{lead['value']}:delta", f"{name}:{lead['value']}:share"],
            )
        else:
            option = (
                f"Find out what drove the rise in {lead['value']}, to see whether it can be repeated "
                f"elsewhere.",
                [f"{name}:{lead['value']}:delta", f"{name}:{lead['value']}:share"],
            )
        findings.append(
            finding(
                f"mover:{name}",
                f"Where the change came from: {name}",
                text,
                facts,
                [f"change:{name}"],
                [option],
            )
        )
    return findings


def _price_volume(w, pv, change, label):
    up = pv["change"] >= 0
    p0, p1 = pv["before"]["per_unit"], pv["after"]["per_unit"]
    facts = {
        "change": w.amount(abs(pv["change"])),
        "volume": w.amount(abs(pv["volume_effect"])),
        "price": w.amount(abs(pv["price_effect"])),
        "p0": w.amount(p0),
        "p1": w.amount(p1),
        "units0": w.count(pv["before"]["units"]),
        "units1": w.count(pv["after"]["units"]),
    }
    more = pv["volume_effect"] >= 0
    higher = pv["price_effect"] >= 0
    parts = []
    if pv["volume_effect"] != 0:
        parts.append(
            f"about {facts['volume']} comes from selling "
            f"{'more' if more else 'fewer'} units ({facts['units0']} to {facts['units1']})"
        )
    if pv["price_effect"] != 0:
        parts.append(
            f"about {facts['price']} comes from a {'higher' if higher else 'lower'} average per "
            f"unit ({facts['p0']} to {facts['p1']})"
        )
    text = (
        f"Of the {facts['change']} {'increase' if up else 'decrease'}, " + " and ".join(parts) + "."
    )
    options = [
        (
            "If the average per unit fell, review recent price changes, discounts or a shift "
            "towards cheaper items; if units fell, review demand and availability.",
            ["price:volume_effect", "price:price_effect"],
        )
    ]
    return finding("price_volume", "Units versus price", text, facts, ["price:split"], options)


def _concentration(w, result, dimension_names, label):
    findings = []
    for seg in result["segments"]:
        name = seg["dimension"]
        if not seg["values"] or seg["top1_share_pct"] is None or seg["distinct"] < 3:
            continue
        top = seg["values"][0]
        top1, top3 = seg["top1_share_pct"], seg["top3_share_pct"]
        if top1 >= 50:
            facts = {"dim": name, "value": top["value"], "share": w.pct(top1)}
            text = f"{top['value']} alone makes up {facts['share']} of {label} by {name.lower()}."
        elif top3 is not None and top3 >= 80 and seg["distinct"] > 3:
            facts = {"dim": name, "share3": w.pct(top3), "n": w.count(seg["distinct"])}
            text = (
                f"The top three values of {name.lower()} make up {facts['share3']} of {label}, out of "
                f"{facts['n']} in total."
            )
        else:
            continue
        options = [
            (
                f"Consider how much of the business depends on {top['value']}: any change there "
                "would move the total noticeably.",
                [f"{name}:{top['value']}:share"],
            )
        ]
        findings.append(
            finding(
                f"concentration:{name}",
                f"Dependence on one {name}",
                text,
                facts,
                [f"segment:{name}"],
                options,
            )
        )
    return findings


def _data_notes(w, result):
    left = result["left_out"]
    if not (left["missing_date"] or left["bad_amount"]):
        return None
    facts, parts = {}, []
    if left["bad_amount"]:
        facts["bad"] = w.count(left["bad_amount"])
        parts.append(f"{facts['bad']} had an amount that could not be read")
    if left["missing_date"]:
        facts["nodate"] = w.count(left["missing_date"])
        facts["worth"] = w.amount(left["amount_left_out"])
        parts.append(f"{facts['nodate']} had no usable date (worth {facts['worth']} in total)")
    facts["total_rows"] = w.count(result["rows_total"])
    text = (
        f"Out of {facts['total_rows']} records, some were left out of every number above: "
        + " and ".join(parts)
        + ". Nothing was guessed or filled in."
    )
    options = [
        (
            "Fixing these in the source file would make the picture more complete.",
            ["data:left_out"],
        )
    ]
    return finding("data_notes", "What was left out", text, facts, ["data:left_out"], options)


def _checked(items):
    kept, withheld = [], []
    for item in items:
        texts = [item["text"]] + [o["text"] for o in item["options"]]
        if all(check_claim(t, item["facts"]) for t in texts):
            item["checked"] = True
            kept.append(item)
        else:
            withheld.append(item["id"])
    return {"findings": kept, "withheld": withheld}
