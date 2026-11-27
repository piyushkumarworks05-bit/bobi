"""Reviewer inputs and the deliberately narrow model output contracts."""

from datetime import date
from typing import Literal
from pydantic import Field, model_validator
from .contracts import Contract
from .broad_contracts import Period


class Factor(Contract):
    label: str = Field(min_length=1, max_length=100)
    numerator: str
    denominator: str | None = None


class InvestigationPlan(Contract):
    dimensions: list[str] = Field(default_factory=list, max_length=2)
    hierarchy: bool = False
    quantity_metric: str | None = None
    product_dimension: str | None = None
    orders_metric: str | None = None
    factors: list[Factor] = Field(default_factory=list, max_length=6)
    custom_factor_method: Literal["shapley"] | None = None
    comparable: bool = False
    empty_buckets: Literal["unknown", "confirmed_zero"] = "unknown"
    bucket: Literal["day", "week", "month", "quarter", "year"] = "day"
    week_start: int | None = Field(default=None, ge=0, le=6)
    fiscal_year_start: int | None = Field(default=None, ge=1, le=12)
    prior_cycles: list[Period] = Field(default_factory=list, max_length=2)
    pack: Literal["general", "ecommerce", "fintech", "travel"] = "general"
    minimum_rows: int = Field(default=30, ge=2)
    top_segments: int = Field(default=5, ge=1, le=20)
    max_hypotheses: int = Field(default=8, ge=1, le=24)
    bootstrap_repeats: int = Field(default=40, ge=10, le=100)
    continue_with_artifacts: bool = False

    @model_validator(mode="after")
    def reviewed_choices(self):
        if len(set(self.dimensions)) != len(self.dimensions):
            raise ValueError("Choose distinct segment dimensions.")
        if self.hierarchy and len(self.dimensions) != 2:
            raise ValueError("A drill-down needs a parent and child dimension.")
        if self.bucket == "week" and self.week_start is None:
            raise ValueError("Confirm the week start.")
        if self.bucket in ("quarter", "year") and self.fiscal_year_start is None:
            raise ValueError("Confirm the fiscal year start.")
        if self.prior_cycles and len(self.prior_cycles) != 2:
            raise ValueError("Provide both historical comparison periods.")
        if self.factors and (
            len(self.factors) < 2 or len({f.label for f in self.factors}) != len(self.factors)
        ):
            raise ValueError("Provide at least two distinctly named factors.")
        if sum(bool(x) for x in (self.quantity_metric, self.orders_metric, self.factors)) > 1:
            raise ValueError("Choose quantity-based mix, orders and AOV, or a custom product tree.")
        if self.quantity_metric and not self.product_column:
            raise ValueError("Select the reviewed product column for price, volume and mix.")
        if self.product_dimension and not self.quantity_metric:
            raise ValueError("A product column is only used for price, volume and mix.")
        if self.custom_factor_method and not self.factors:
            raise ValueError("Supply the reviewed factors for the alternative method.")
        if self.factors and not (self.order_measure or self.custom_factor_method):
            raise ValueError(
                "Select Shapley explicitly for a custom tree, or supply orders and target / orders."
            )
        if self.order_measure == "target":
            raise ValueError("Select a separate confirmed order measure.")
        return self

    @property
    def product_column(self):
        if self.product_dimension:
            return self.product_dimension
        if len(self.dimensions) == 1:
            return self.dimensions[0]
        return None

    @property
    def order_measure(self):
        if self.orders_metric:
            return self.orders_metric
        if self.custom_factor_method or len(self.factors) != 2:
            return None
        for orders, aov in (self.factors, reversed(self.factors)):
            if (
                orders.denominator is None
                and aov.numerator == "target"
                and aov.denominator == orders.numerator
            ):
                return orders.numerator
        return None


class Annotation(Contract):
    event_type: Literal[
        "price",
        "promotion",
        "launch",
        "stockout",
        "outage",
        "campaign",
        "policy",
        "seasonality",
        "holiday",
        "other",
    ]
    start: str
    end: str
    scope: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=300)
    note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def dates(self):
        start, end = date.fromisoformat(self.start), date.fromisoformat(self.end)
        if start.isoformat() != self.start or end.isoformat() != self.end or start > end:
            raise ValueError("Use ordered ISO dates.")
        return self


class Hypothesis(Contract):
    target: str
    test: Literal["segment_contribution", "factor_attribution", "single_event", "time_alignment"]
    expected_direction: Literal["increase", "decrease"]
    period: Literal["comparison"]
    annotation: str | None = None


class Hypotheses(Contract):
    hypotheses: list[Hypothesis] = Field(max_length=24)


class Sentence(Contract):
    target: str
    label: Literal["FACT", "CORRELATION", "HYPOTHESIS"]
    template: Literal["quantity", "pattern", "possible_mechanism"]
    references: list[str] = Field(min_length=1, max_length=4)


class ExplanationPlan(Contract):
    sentences: list[Sentence] = Field(max_length=24)
