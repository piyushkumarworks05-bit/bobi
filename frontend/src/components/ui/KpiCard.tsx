"use client";

import type { Kpi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Sparkline } from "@/components/charts/Charts";
import { ChangeChip } from "./Pill";

/** KPI tile: every string is shown exactly as the API sent it. */
export function KpiCard({
  kpi,
  onInk,
  tone = "glass",
  className,
}: {
  kpi: Kpi;
  onInk?: boolean;
  /** Off-ink background: glass on the canvas, surface inside a glass panel. */
  tone?: "glass" | "surface";
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-3 rounded-card p-5", onInk ? "ink" : tone, className)}>
      <div className="flex items-start justify-between gap-3">
        <p className={cn("text-ui font-medium", onInk ? "text-on-ink-2" : "text-fg-2")}>{kpi.label}</p>
        <ChangeChip change={kpi.change} onInk={onInk} />
      </div>
      <p className="font-display text-h3 font-semibold tabular-nums">{kpi.value}</p>
      <div className="mt-auto flex min-h-10 items-end gap-3">
        {kpi.trend.length > 0 ? (
          <Sparkline values={kpi.trend} label={`${kpi.label} trend`} onInk={onInk} />
        ) : null}
      </div>
      {kpi.note && <p className={cn("text-meta", onInk ? "text-on-ink-2" : "text-fg-2")}>{kpi.note}</p>}
    </div>
  );
}
