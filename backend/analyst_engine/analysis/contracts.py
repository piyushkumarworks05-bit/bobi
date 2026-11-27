"""Strict public contracts. Unsupported expressions fail closed."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Filter(Contract):
    column: str
    op: Literal["eq", "ieq", "ne", "gt", "ge", "lt", "le", "is_null", "not_null"]
    value: str | None = None
    kind: Literal["text", "number", "date"] = "text"


class Conversion(Contract):
    source_currency: str
    target_currency: str
    rate: str
    rate_date: str
    owner: str


class Metric(Contract):
    name: str = Field(min_length=1, max_length=200)
    definition: str = Field(min_length=1, max_length=4000)
    table: str
    column: str | None = None
    aggregate: Literal["sum", "count", "mean", "min", "max"] = "sum"
    filters: list[Filter] = Field(default_factory=list, max_length=30)
    owner: str = Field(min_length=1)
    currency: str | None = None
    conversion: Conversion | None = None
    nonnegative: bool = False
    percentage: bool = False
    shares: bool = False
    known_figure: str | None = None

    @model_validator(mode="after")
    def column_required(self):
        if self.aggregate != "count" and self.column is None:
            raise ValueError("An aggregate requires a column.")
        if self.shares and not self.percentage:
            raise ValueError("Shares must be explicitly defined as percentages.")
        return self


class Plan(Contract):
    status: Literal["ready", "needs_definition", "cannot_answer"]
    metric_id: str | None = None
    tables: list[str] = Field(default_factory=list, max_length=2)
    filters: list[Filter] = Field(default_factory=list, max_length=30)
    group_by: list[str] = Field(default_factory=list, max_length=3)
    time_window: Filter | None = None
    join_id: str | None = None
    interpretation: str = Field(min_length=1, max_length=4000)
    choices: list[str] = Field(default_factory=list, max_length=5)
    proposed_definition: dict | None = None


class GeneratedCode(Contract):
    language: Literal["sql", "python"]
    code: str = Field(min_length=1, max_length=24000)


class Claim(Contract):
    label: Literal["FACT", "CORRELATION", "HYPOTHESIS"]
    text: str = Field(min_length=1, max_length=2000)
    references: list[str] = Field(min_length=1, max_length=20)


class Explanation(Contract):
    claims: list[Claim] = Field(min_length=1, max_length=20)


class Join(Contract):
    left: str
    right: str
    left_key: str
    right_key: str
    kind: Literal["left", "inner"] = "left"
    cardinality: Literal["many_to_one", "one_to_one"] = "many_to_one"
    allow_orphans: bool = False
    owner: str = Field(min_length=1)


class AnalysisConfig(Contract):
    sample_rows: int = Field(default=20, ge=0, le=100)
    max_result_rows: int = Field(default=1000, ge=1, le=10000)
    max_source_rows: int = Field(default=100000, ge=1, le=1000000)
    max_payload_bytes: int = Field(default=128000, ge=1024, le=1000000)
    minimum_sample: int = Field(default=5, ge=1)
    broad_minimum_sample: int = Field(default=30, ge=1)
    wall_seconds: int = Field(default=8, ge=1, le=60)
    cpu_seconds: int = Field(default=4, ge=1, le=30)
    memory_mb: int = Field(default=768, ge=128, le=4096)
    sql_memory_mb: int = Field(default=128, ge=32, le=1024)
    output_bytes: int = Field(default=1000000, ge=1024, le=8000000)
    enable_python: bool = False
