"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { AlertCircle, ArrowRight } from "lucide-react";
import type { Chart } from "@/lib/api";
import { cn } from "@/lib/cn";
import { AreaTrendChart, BarChartBasic, MultiLineChart } from "@/components/charts/Charts";

/** The engine's own error text, shown as-is, with one way forward. */
export function ErrorState({
  message,
  action,
  className,
}: {
  message: string;
  action?: { href: string; label: string } | { onClick: () => void; label: string };
  className?: string;
}) {
  return (
    <div role="alert" className={cn("surface flex flex-col items-start gap-4 rounded-card p-6", className)}>
      <div className="flex items-start gap-3">
        <AlertCircle aria-hidden size={20} strokeWidth={1.75} className="mt-0.5 shrink-0 text-down" />
        <p className="max-w-[60ch] text-body text-fg">{message}</p>
      </div>
      {action &&
        ("href" in action ? (
          <Link
            href={action.href}
            className="inline-flex h-10 items-center gap-2 rounded-full bg-ink px-4 text-ui font-medium text-on-ink transition-opacity hover:opacity-90"
          >
            {action.label}
            <ArrowRight aria-hidden size={16} strokeWidth={1.75} />
          </Link>
        ) : (
          <button
            type="button"
            onClick={action.onClick}
            className="inline-flex h-10 items-center gap-2 rounded-full bg-ink px-4 text-ui font-medium text-on-ink transition-opacity hover:opacity-90"
          >
            {action.label}
          </button>
        ))}
    </div>
  );
}

/** Table that scrolls inside its card. Cells are API strings, shown untouched. */
export function DataTable({
  columns,
  rows,
  flagged,
  caption,
  className,
}: {
  columns: string[];
  rows: string[][];
  /** (rowIndex, columnName) → highlight this cell. */
  flagged?: (row: number, column: string) => boolean;
  caption?: string;
  className?: string;
}) {
  return (
    <div
      className={cn("overflow-auto rounded-[16px] shadow-[inset_0_0_0_1px_var(--line)]", className)}
      tabIndex={0}
      role="region"
      aria-label={caption ?? "Data table"}
    >
      <table className="w-full border-collapse text-left text-ui">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead className="sticky top-0 z-[1] bg-surface">
          <tr>
            {columns.map((c) => (
              <th
                key={c}
                scope="col"
                className="whitespace-nowrap border-b border-line px-3 py-2.5 font-mono text-meta font-medium text-fg-2"
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line last:border-0">
              {r.map((cell, j) => {
                const flag = flagged?.(i, columns[j]);
                return (
                  <td
                    key={j}
                    className={cn("whitespace-nowrap px-3 py-2.5 tabular-nums text-fg", flag && "cell-flag font-medium")}
                  >
                    {cell === "" ? <span className="text-fg-3">(blank)</span> : cell}
                    {flag && <span className="sr-only"> (needs your check)</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const longLabels = (x: string[]) => x.length > 6 || x.some((l) => l.length > 12);

/** One dashboard chart from the API: type line or bar. */
export function ChartView({ chart, onInk, height = 260 }: { chart: Chart; onInk?: boolean; height?: number }) {
  if (chart.type === "line") {
    return chart.series.length === 1 ? (
      <AreaTrendChart title={chart.title} x={chart.x} series={chart.series[0]} height={height} onInk={onInk} />
    ) : (
      <MultiLineChart title={chart.title} x={chart.x} series={chart.series} height={height} />
    );
  }
  const time = /\b(19|20)\d{2}\b/.test(chart.x[0] ?? "");
  const horizontal = !time && longLabels(chart.x);
  return (
    <BarChartBasic
      title={chart.title}
      x={chart.x}
      series={chart.series}
      height={horizontal ? Math.max(height, chart.x.length * 34 + 24) : height}
      horizontal={horizontal}
      categorical={!time}
    />
  );
}

export function SectionTitle({ children, action, id }: { children: ReactNode; action?: ReactNode; id?: string }) {
  return (
    <div className="mb-4 flex items-end justify-between gap-4">
      <h2 id={id} className="text-h4 font-semibold text-fg">
        {children}
      </h2>
      {action}
    </div>
  );
}

/** Keyboard key hint. */
export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="inline-flex h-5 min-w-5 items-center justify-center rounded-[6px] px-1 font-mono text-[11px] text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]">
      {children}
    </kbd>
  );
}
