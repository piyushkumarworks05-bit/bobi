"""What each column is, read from names and values. Used to phrase questions and pick KPIs."""

import re
from datetime import date

from ..checks import parse_dates
from ..errors import EngineError
from ..numbers import number


def words(name):
    expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name or "")
    return set(re.sub(r"[^a-z0-9]+", "_", expanded.casefold()).strip("_").split("_"))


def as_number(value):
    if value in (None, ""):
        return None
    try:
        return number(value)
    except EngineError:
        return None


def as_date(value):
    if value in (None, ""):
        return None
    try:
        found = parse_dates(value)
    except (TypeError, ValueError):
        return None
    days = {d.date() for d in found}
    return days.pop() if len(days) == 1 else None


class Columns:
    """Kinds: id, date, email, numeric, category, text."""

    MONEY = ("revenue", "sales", "gmv", "amount", "total", "value")

    def __init__(self, table):
        self.table = table
        self.name = {c["id"]: c["name"] for c in table.columns}
        self.order = [c["id"] for c in table.columns]
        self.kind = {cid: self._kind(cid) for cid in self.order}

    def values(self, cid):
        return [r[cid] for r in self.table.rows if r[cid] not in (None, "")]

    def _kind(self, cid):
        w = words(self.name[cid])
        present = self.values(cid)
        if "email" in w:
            return "email"
        if w & {"id", "identifier", "sku", "code"} or self.name[cid].casefold() in ("customer", "user"):
            return "id"
        if present and sum(as_number(v) is not None for v in present) / len(present) >= 0.8:
            return "numeric"
        if present:
            dated = sum(as_date(v) is not None for v in present[:500])
            if dated / min(len(present), 500) >= 0.8:
                return "date"
        distinct = {v.strip() for v in present}
        if present and len(distinct) <= 50 and len(distinct) <= max(2, len(present) // 2):
            return "category"
        return "text"

    def first(self, kind, prefer=()):
        candidates = [c for c in self.order if self.kind[c] == kind]
        for token in prefer:
            for c in candidates:
                if token in words(self.name[c]):
                    return c
        return candidates[0] if candidates else None

    @property
    def revenue(self):
        numeric = [c for c in self.order if self.kind[c] == "numeric"]
        for token in self.MONEY:
            for c in numeric:
                if token in words(self.name[c]):
                    return c
        return None

    @property
    def date(self):
        return self.first("date", prefer=("order", "date", "created"))

    @property
    def order_id(self):
        ids = [c for c in self.order if self.kind[c] == "id"]
        for c in ids:
            if words(self.name[c]) & {"order", "invoice", "transaction", "txn", "booking"}:
                return c
        return None

    @property
    def customer(self):
        for c in self.order:
            w = words(self.name[c])
            if w & {"customer", "client", "buyer", "user"} or self.kind[c] == "email":
                return c
        return None

    @property
    def status(self):
        for c in self.order:
            if self.kind[c] == "category" and words(self.name[c]) & {"status", "state"}:
                return c
        return None

    @property
    def categories(self):
        skip = {self.status}
        return [c for c in self.order if self.kind[c] == "category" and c not in skip]

    def label_column(self):
        """A column that names a row for people: order id, else the first column."""
        return self.order_id or self.first("id") or self.order[0]


def today():
    return date.today()


def readable(name):
    """A column name as people say it, for use mid-sentence: 'product_name' -> 'product name'.
    Plain names are kept as written."""
    if not re.search(r"[_\-.]|[a-z][A-Z]", name or ""):
        return name
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return " ".join(re.sub(r"[_\-.]+", " ", spaced).split()).lower()
