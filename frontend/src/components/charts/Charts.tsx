"use client";

import { useId } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { cn } from "@/lib/cn";
import { DIVERGING, SEQUENTIAL, axisTick, seriesColor, useChartAnimation, useChartTheme } from "./theme";

/*
 * Values are plotted raw. Display strings (tooltip values, axis ticks) come from the API as
 * `series.labels` and `y_ticks`; the frontend never rounds or reformats business numbers.
 * Without them (sample charts), the raw value is shown as-is.
 */

type Series = { name: string; values: number[]; labels?: string[] };
export type AxisTicks = { value: number; label: string }[];

const LABEL = "__label:";

function toRows(x: string[], series: Series[]) {
  return x.map((label, i) => {
    const row: Record<string, string | number> = { x: label };
    series.forEach((s) => {
      row[s.name] = s.values[i];
      if (s.labels?.[i] !== undefined) row[LABEL + s.name] = s.labels[i];
    });
    return row;
  });
}

/** Value-axis props: the API's tick positions and their labels, shown exactly as sent. */
function valueAxis(ticks?: AxisTicks) {
  if (!ticks?.length) return {};
  const byValue = new Map(ticks.map((t) => [t.value, t.label]));
  return {
    ticks: ticks.map((t) => t.value),
    domain: [ticks[0].value, ticks[ticks.length - 1].value] as [number, number],
    interval: 0 as const,
    tickFormatter: (v: number) => byValue.get(v) ?? String(v),
  };
}

/* ---------------------------------------------------------------- tooltip */

type TipPayload = { name?: string | number; value?: unknown; color?: string; payload?: Record<string, unknown> };

function GlassTooltip({
  active,
  label,
  payload,
  hideSeriesName,
}: {
  active?: boolean;
  label?: string | number;
  payload?: TipPayload[];
  hideSeriesName?: boolean;
}) {
  if (!active || !payload?.length) return null;
  const rows = payload.filter((p) => p.name !== "__base");
  return (
    <div className="glass min-w-36 rounded-[14px] px-3 py-2.5 text-meta" data-theme-inherit>
      <p className="mb-1.5 font-medium text-fg">{label}</p>
      <ul className="flex flex-col gap-1">
        {rows.map((p) => (
          <li key={String(p.name)} className="flex items-center justify-between gap-4">
            <span className="inline-flex items-center gap-1.5 text-fg-2">
              <span aria-hidden className="size-2 rounded-full" style={{ background: p.color }} />
              {hideSeriesName ? "Value" : p.name}
            </span>
            <span className="font-mono font-medium tabular-nums text-fg">
              {String(p.payload?.[LABEL + String(p.name)] ?? p.value)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Wrapper that gives every chart a fixed height (no layout shift) and an accessible name. */
function Frame({ label, height, children, className }: { label: string; height: number; children: React.ReactNode; className?: string }) {
  return (
    <figure role="img" aria-label={label} className={cn("w-full", className)} style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        {children as React.ReactElement}
      </ResponsiveContainer>
    </figure>
  );
}

const margin = { top: 8, right: 8, bottom: 0, left: 0 };

/* ------------------------------------------------- primary single series */

export function AreaTrendChart({
  title,
  x,
  series,
  height = 260,
  onInk,
  yTicks,
}: {
  title: string;
  x: string[];
  series: Series;
  height?: number;
  onInk?: boolean;
  yTicks?: AxisTicks;
}) {
  const t = useChartTheme();
  const anim = useChartAnimation();
  const gid = useId().replace(/:/g, "");
  const stroke = onInk ? t.primaryOnInk : t.primary;
  const data = toRows(x, [series]);
  return (
    <Frame label={title} height={height}>
      <AreaChart data={data} margin={margin}>
        <defs>
          <linearGradient id={`g${gid}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={stroke} stopOpacity={0.22} />
            <stop offset="100%" stopColor={stroke} stopOpacity={0} />
          </linearGradient>
          {onInk && (
            <filter id={`glow${gid}`} x="-20%" y="-20%" width="140%" height="140%">
              <feGaussianBlur stdDeviation="3" result="b" />
              <feMerge>
                <feMergeNode in="b" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          )}
        </defs>
        <CartesianGrid vertical={false} stroke={onInk ? t.gridOnInk : t.grid} />
        <XAxis dataKey="x" tickLine={false} axisLine={false} tick={axisTick(onInk ? t.axisOnInk : t.axis)} minTickGap={24} dy={6} />
        <YAxis tickLine={false} axisLine={false} tick={axisTick(onInk ? t.axisOnInk : t.axis)} width="auto" {...valueAxis(yTicks)} />
        <Tooltip content={<GlassTooltip />} cursor={{ stroke: onInk ? t.gridOnInk : t.grid, strokeWidth: 1 }} />
        <Area
          type="monotone"
          dataKey={series.name}
          stroke={stroke}
          strokeWidth={2}
          fill={`url(#g${gid})`}
          filter={onInk ? `url(#glow${gid})` : undefined}
          dot={false}
          activeDot={{ r: 4, strokeWidth: 2, stroke: onInk ? "transparent" : "var(--surface)" }}
          {...anim}
        />
      </AreaChart>
    </Frame>
  );
}

/* --------------------------------------------------------- multi-series */

export function MultiLineChart({
  title,
  x,
  series,
  height = 260,
  yTicks,
}: {
  title: string;
  x: string[];
  series: Series[];
  height?: number;
  yTicks?: AxisTicks;
}) {
  const t = useChartTheme();
  const anim = useChartAnimation();
  const data = toRows(x, series);
  return (
    <Frame label={title} height={height}>
      <LineChart data={data} margin={margin}>
        <CartesianGrid vertical={false} stroke={t.grid} />
        <XAxis dataKey="x" tickLine={false} axisLine={false} tick={axisTick(t.axis)} minTickGap={24} dy={6} />
        <YAxis tickLine={false} axisLine={false} tick={axisTick(t.axis)} width="auto" {...valueAxis(yTicks)} />
        <Tooltip content={<GlassTooltip />} cursor={{ stroke: t.grid }} />
        {series.map((s, i) => (
          <Line
            key={s.name}
            type="monotone"
            dataKey={s.name}
            stroke={seriesColor(i, s.name)}
            strokeWidth={2}
            // Dashes on alternate series keep lines apart in greyscale.
            strokeDasharray={i % 2 === 1 ? "5 4" : undefined}
            dot={false}
            activeDot={{ r: 4 }}
            {...anim}
          />
        ))}
      </LineChart>
    </Frame>
  );
}

/* ------------------------------------------------------------------ bars */

export function BarChartBasic({
  title,
  x,
  series,
  height = 260,
  horizontal,
  categorical,
  yTicks,
}: {
  title: string;
  x: string[];
  series: Series[];
  height?: number;
  /** Value-axis ticks with display labels, from the API. */
  yTicks?: AxisTicks;
  /** Horizontal bars for long category names (products, cities). */
  horizontal?: boolean;
  /** Colour each bar by category instead of by series. */
  categorical?: boolean;
}) {
  const t = useChartTheme();
  const anim = useChartAnimation();
  const data = toRows(x, series);
  const single = series.length === 1;
  return (
    <Frame label={title} height={height}>
      <BarChart
        data={data}
        margin={horizontal ? { ...margin, right: 28 } : margin}
        layout={horizontal ? "vertical" : "horizontal"}
        barCategoryGap="24%"
      >
        <CartesianGrid vertical={horizontal} horizontal={!horizontal} stroke={t.grid} />
        {horizontal ? (
          <>
            <XAxis type="number" tickLine={false} axisLine={false} tick={axisTick(t.axis)} minTickGap={12} {...valueAxis(yTicks)} />
            <YAxis type="category" dataKey="x" tickLine={false} axisLine={false} tick={axisTick(t.axis)} width="auto" />
          </>
        ) : (
          <>
            <XAxis dataKey="x" tickLine={false} axisLine={false} tick={axisTick(t.axis)} minTickGap={16} dy={6} />
            <YAxis tickLine={false} axisLine={false} tick={axisTick(t.axis)} width="auto" {...valueAxis(yTicks)} />
          </>
        )}
        <Tooltip content={<GlassTooltip hideSeriesName={single} />} cursor={{ fill: t.cursor }} />
        {series.map((s, i) => (
          <Bar
            key={s.name}
            dataKey={s.name}
            fill={single ? t.primary : seriesColor(i, s.name)}
            radius={horizontal ? [0, 6, 6, 0] : [6, 6, 0, 0]}
            maxBarSize={horizontal ? 22 : 40}
            {...anim}
          >
            {categorical && single && data.map((_, j) => <Cell key={j} fill={seriesColor(j)} />)}
          </Bar>
        ))}
      </BarChart>
    </Frame>
  );
}

/* ------------------------------------------------------------- sparkline */

export function Sparkline({ values, label, onInk, height = 40 }: { values: number[]; label: string; onInk?: boolean; height?: number }) {
  const t = useChartTheme();
  const anim = useChartAnimation();
  const gid = useId().replace(/:/g, "");
  if (!values.length) return null;
  const stroke = onInk ? t.primaryOnInk : t.primary;
  const data = values.map((v, i) => ({ i, v }));
  return (
    <figure role="img" aria-label={label} style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 2, right: 0, bottom: 2, left: 0 }}>
          <defs>
            <linearGradient id={`s${gid}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={stroke} stopOpacity={0.22} />
              <stop offset="100%" stopColor={stroke} stopOpacity={0} />
            </linearGradient>
          </defs>
          <Area type="monotone" dataKey="v" stroke={stroke} strokeWidth={1.5} fill={`url(#s${gid})`} dot={false} {...anim} />
        </AreaChart>
      </ResponsiveContainer>
    </figure>
  );
}

/* ------------------------------------------------------------- waterfall */

export type WaterfallStep = { label: string; value: number; kind: "total" | "delta" };

export function WaterfallChart({ title, steps, height = 260 }: { title: string; steps: WaterfallStep[]; height?: number }) {
  const t = useChartTheme();
  const anim = useChartAnimation();
  let running = 0;
  const data = steps.map((s) => {
    if (s.kind === "total") {
      running = s.value;
      return { x: s.label, __base: 0, Change: s.value, kind: "total", value: s.value };
    }
    const base = s.value >= 0 ? running : running + s.value;
    running += s.value;
    return { x: s.label, __base: base, Change: Math.abs(s.value), kind: s.value >= 0 ? "up" : "down", value: s.value };
  });
  return (
    <Frame label={title} height={height}>
      <BarChart data={data} margin={margin} barCategoryGap="20%">
        <CartesianGrid vertical={false} stroke={t.grid} />
        <XAxis dataKey="x" tickLine={false} axisLine={false} tick={axisTick(t.axis)} interval={0} dy={6} />
        <YAxis tickLine={false} axisLine={false} tick={axisTick(t.axis)} width="auto" />
        <Tooltip
          cursor={{ fill: t.cursor }}
          content={({ active, payload, label }) => (
            <GlassTooltip
              active={active}
              label={label}
              hideSeriesName
              payload={
                payload?.length
                  ? [{ name: "v", value: (payload[0].payload as { value: number }).value, color: (payload[1] ?? payload[0]).color }]
                  : []
              }
            />
          )}
        />
        <Bar dataKey="__base" stackId="w" fill="transparent" isAnimationActive={false} />
        <Bar dataKey="Change" stackId="w" radius={[6, 6, 0, 0]} maxBarSize={44} {...anim}>
          {data.map((d, i) => (
            <Cell key={i} fill={d.kind === "total" ? t.primary : d.kind === "up" ? t.up : t.down} />
          ))}
        </Bar>
      </BarChart>
    </Frame>
  );
}

/* --------------------------------------------------------- diverging bar */

export function DivergingBarChart({
  title,
  rows,
  height = 240,
}: {
  title: string;
  /** value is the gap vs target; strength 0..2 picks the shade (0 = near zero). */
  rows: { label: string; value: number; strength: 0 | 1 | 2 }[];
  height?: number;
}) {
  const t = useChartTheme();
  const anim = useChartAnimation();
  const shade = (r: (typeof rows)[number]) =>
    r.strength === 0 ? DIVERGING[2] : r.value < 0 ? DIVERGING[2 - r.strength] : DIVERGING[2 + r.strength];
  const data = rows.map((r) => ({ x: r.label, Gap: r.value, fill: shade(r) }));
  return (
    <Frame label={title} height={height}>
      <BarChart data={data} layout="vertical" margin={margin} barCategoryGap="24%">
        <CartesianGrid horizontal={false} stroke={t.grid} />
        <XAxis type="number" tickLine={false} axisLine={false} tick={axisTick(t.axis)} />
        <YAxis type="category" dataKey="x" tickLine={false} axisLine={false} tick={axisTick(t.axis)} width={96} />
        <ReferenceLine x={0} stroke={t.axis} />
        <Tooltip content={<GlassTooltip hideSeriesName />} cursor={{ fill: t.cursor }} />
        <Bar dataKey="Gap" maxBarSize={20} radius={4} {...anim}>
          {data.map((d, i) => (
            <Cell key={i} fill={d.fill} stroke={d.fill === DIVERGING[2] ? t.axis : undefined} />
          ))}
        </Bar>
      </BarChart>
    </Frame>
  );
}

/* --------------------------------------------------------------- heatmap */

export function Heatmap({
  title,
  rows,
  cols,
  levels,
  valueLabels,
}: {
  title: string;
  rows: string[];
  cols: string[];
  /** levels[r][c] in 0..4 → sequential palette step. */
  levels: number[][];
  /** Display strings for the tooltip/aria, same shape as levels. */
  valueLabels: string[][];
}) {
  return (
    <figure aria-label={title} className="w-full overflow-x-auto">
      <table className="w-full border-separate border-spacing-1 text-meta">
        <thead>
          <tr>
            <th className="w-12" />
            {cols.map((c) => (
              <th key={c} scope="col" className="pb-1 text-center font-normal text-fg-3">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, ri) => (
            <tr key={r}>
              <th scope="row" className="pr-2 text-left font-normal text-fg-3">
                {r}
              </th>
              {cols.map((c, ci) => (
                <td key={c} className="p-0">
                  <span
                    role="img"
                    title={`${r} ${c}: ${valueLabels[ri][ci]}`}
                    aria-label={`${r} ${c}: ${valueLabels[ri][ci]}`}
                    className="block h-8 min-w-8 rounded-[6px]"
                    style={{ background: SEQUENTIAL[levels[ri][ci]] }}
                  />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <figcaption className="mt-3 flex items-center gap-2 text-meta text-fg-2">
        Low
        <span className="flex overflow-hidden rounded-full">
          {SEQUENTIAL.map((c) => (
            <span key={c} className="h-2 w-6" style={{ background: c }} />
          ))}
        </span>
        High
      </figcaption>
    </figure>
  );
}

/* ---------------------------------------------------------------- legend */

export function Legend({ names }: { names: string[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-meta text-fg-2">
      {names.map((n, i) => (
        <li key={n} className="inline-flex items-center gap-1.5">
          <span aria-hidden className="h-0.5 w-3 rounded-full" style={{ background: seriesColor(i, n) }} />
          {n}
        </li>
      ))}
    </ul>
  );
}
