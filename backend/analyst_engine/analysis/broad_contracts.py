"""Reviewer-owned Module 6 definitions. Model plans must reproduce these exactly."""

from typing import Literal
from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import Field, model_validator
from .contracts import Contract, Plan


class Period(Contract):
    label: str = Field(min_length=1, max_length=100)
    start: str
    end: str

    @model_validator(mode="after")
    def boundaries(self):
        start, end = date.fromisoformat(self.start), date.fromisoformat(self.end)
        if self.start != start.isoformat() or self.end != end.isoformat():
            raise ValueError("Use YYYY-MM-DD for period boundaries.")
        if start >= end:
            raise ValueError(
                "Periods use start-inclusive, end-exclusive dates; end must follow start."
            )
        return self


class BroadDefinition(Contract):
    name: str = Field(min_length=1, max_length=200)
    owner: str = Field(min_length=1)
    operation: Literal[
        "comparison", "derived", "ranking", "multiple", "distribution", "series", "relationship"
    ]
    metric_ids: list[str] = Field(min_length=1, max_length=4)
    group_by: list[str] = Field(default_factory=list, max_length=2)
    date_column: str | None = None
    date_format: Literal["ISO", "DD/MM/YYYY", "MM/DD/YYYY"] | None = None
    timezone: str | None = None
    reference_date: str | None = None
    event_policy: str | None = Field(default=None, max_length=2000)
    periods: list[Period] = Field(default_factory=list, max_length=2)
    bucket: Literal["day", "week", "month", "quarter", "year"] | None = None
    week_start: int | None = Field(default=None, ge=0, le=6)
    fiscal_year_start: int | None = Field(default=None, ge=1, le=12)
    period_over_period: bool = False
    derived: Literal["ratio", "difference", "share"] | None = None
    ratio_method: Literal["ratio_of_sums", "average_of_ratios"] = "ratio_of_sums"
    direction: Literal["top", "bottom"] = "top"
    n: int = Field(default=5, ge=1, le=1000)
    ties: Literal["include", "exact_lexical"] | None = None
    include_other: Literal[True] = True
    unit_columns: list[str] = Field(default_factory=list, max_length=4)
    units_statement: str = Field(min_length=1, max_length=2000)
    small_base: str = "1"

    @model_validator(mode="after")
    def explicit_interpretations(self):
        temporal = self.operation in ("comparison", "series") or bool(self.periods)
        if self.bucket is not None and self.operation != "series":
            raise ValueError("A time bucket is only valid for a time series.")
        if self.date_column and not temporal:
            raise ValueError("Set a period range to use a date column for this analysis.")
        if len(set(self.group_by)) != len(self.group_by):
            raise ValueError("Choose distinct grouping columns.")
        if len({p.label for p in self.periods}) != len(self.periods):
            raise ValueError("Choose distinct period labels.")
        if temporal:
            if not all(
                (
                    self.date_column,
                    self.date_format,
                    self.timezone,
                    self.reference_date,
                    self.event_policy,
                )
            ):
                raise ValueError(
                    "Confirm the period date column, date format, timezone, reference date and cancellation/refund period policy."
                )
            if date.fromisoformat(self.reference_date).isoformat() != self.reference_date:
                raise ValueError("Use YYYY-MM-DD for the reference date.")
            try:
                ZoneInfo(self.timezone)
            except ZoneInfoNotFoundError as exc:
                raise ValueError("Unknown timezone.") from exc
        if self.operation == "comparison" and len(self.periods) != 2:
            raise ValueError(
                "Confirm both explicit period ranges; relative dates are never taken from the machine clock."
            )
        if self.operation == "series" and not self.bucket:
            raise ValueError("Confirm the time bucket.")
        if self.bucket == "week" and self.week_start is None:
            raise ValueError("Which weekday starts the week? Monday is index zero.")
        if self.bucket in ("quarter", "year") and self.fiscal_year_start is None:
            raise ValueError("Which month starts the fiscal year?")
        if self.operation == "ranking" and (not self.group_by or not self.ties):
            raise ValueError("Confirm the grouping and tie policy.")
        if self.operation in ("derived", "relationship") and len(self.metric_ids) != 2:
            raise ValueError("Select two confirmed metrics.")
        if self.operation == "derived" and not self.derived:
            raise ValueError("Confirm ratio, difference or share.")
        if self.ratio_method == "average_of_ratios" and not (
            self.operation == "derived" and self.derived == "ratio"
        ):
            raise ValueError("Average of ratios must be an explicitly confirmed ratio definition.")
        if (
            self.operation in ("ranking", "distribution", "series", "comparison")
            and len(self.metric_ids) != 1
        ):
            raise ValueError("This view requires one metric; use multiple for several measures.")
        if self.operation == "relationship" and (self.group_by or self.periods):
            raise ValueError(
                "Relationships compare paired source rows without grouping or periods."
            )
        if self.operation != "comparison" and len(self.periods) > 1:
            raise ValueError("Only comparison accepts two periods.")
        if len(set(self.metric_ids)) != len(self.metric_ids):
            raise ValueError("Metric references must be distinct.")
        return self


class BroadPlan(Plan):
    broad_definition_id: str | None = None
    broad_spec: BroadDefinition | None = None
    # The reviewed preview explicitly states completeness; the model cannot suppress it.
    periods_complete: list[bool] = Field(default_factory=list, max_length=2)
