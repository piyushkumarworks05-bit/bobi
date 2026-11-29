"use client";

import { useEffect, useState, type ReactNode } from "react";
import { ArrowRight, Bell, Check, Download, MoreHorizontal, Plus, Settings, Undo2, Upload } from "lucide-react";
import { APP_NAME, USE_MOCK } from "@/config";
import { api, ApiError, resetMock, type Insights, type QuestionList, type Status } from "@/lib/api";
import { ThemeScope, type Theme } from "@/lib/theme";
import { cn } from "@/lib/cn";
import mock from "@/mocks/api-responses.json";
import { Button, IconButton } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Checkbox, Field, Input, OptionTile, SearchPill, SegmentedProgress, Skeleton } from "@/components/ui/Form";
import { KpiCard } from "@/components/ui/KpiCard";
import { ChangeChip, CountPill, FindingLabel, Pill, PillButton, SeverityDot, StagePill } from "@/components/ui/Pill";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import {
  AreaTrendChart,
  BarChartBasic,
  DivergingBarChart,
  Heatmap,
  Legend,
  MultiLineChart,
  WaterfallChart,
} from "@/components/charts/Charts";
import { CATEGORICAL, DIVERGING, OTHER, SEQUENTIAL } from "@/components/charts/theme";
import type { Chart, Kpi, Question } from "@/lib/api";

/*
 * Real engine output from the mock file is used wherever it exists. Chart types the engine does
 * not produce yet (multi-series, waterfall, diverging, heatmap) use small sample sets, each
 * marked "Sample data" on screen.
 */
const insights = mock["GET /projects/{id}/insights"] as unknown as Insights;
const charts = (mock["GET /projects/{id}/dashboard"] as unknown as { charts: Chart[] }).charts;
const firstQuestion = (mock["GET /projects/{id}/questions"] as unknown as QuestionList).questions[0] as Question;

const SECTIONS = [
  ["colour", "Colour"],
  ["type", "Type"],
  ["surfaces", "Surfaces"],
  ["buttons", "Buttons"],
  ["pills", "Pills and labels"],
  ["forms", "Forms and answers"],
  ["data", "Data tables"],
  ["kpis", "KPIs and summary"],
  ["charts", "Charts"],
  ["themes", "Both themes"],
  ["api", "API and mock mode"],
] as const;

export function Styleguide() {
  return (
    <div className="mx-auto max-w-[1280px] px-4 pb-24 sm:px-6 lg:px-8">
      <header className="glass sticky top-4 z-30 mt-4 flex items-center justify-between gap-4 rounded-full py-2 pl-5 pr-2">
        <div className="flex min-w-0 items-center gap-3">
          <span className="inline-flex size-7 items-center justify-center rounded-full bg-ink font-display text-meta font-semibold text-on-ink">
            B
          </span>
          <p className="truncate text-ui font-semibold">
            {APP_NAME} <span className="font-normal text-fg-2">styleguide</span>
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="hidden items-center gap-2 text-meta text-fg-2 sm:inline-flex">
            <span aria-hidden className={cn("size-2 rounded-full", USE_MOCK ? "bg-fg-3" : "bg-up")} />
            {USE_MOCK ? "Demo data" : "Backend connected"}
          </span>
          <ThemeToggle />
        </div>
      </header>

      <div className="mt-16 grid gap-12 lg:grid-cols-[200px_1fr]">
        <nav aria-label="Sections" className="hidden lg:block">
          <ul className="sticky top-28 flex flex-col gap-1 text-ui">
            {SECTIONS.map(([id, label]) => (
              <li key={id}>
                <a
                  href={`#${id}`}
                  className="block rounded-full px-3 py-1.5 text-fg-2 transition-colors duration-[160ms] hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] hover:text-fg"
                >
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <main className="flex min-w-0 flex-col gap-20">
          <div className="rise max-w-2xl">
            <h1 className="text-h2 sm:text-h1">Monochrome glass. Colour only for data.</h1>
            <p className="mt-4 text-body text-fg-2">
              Every token, component and chart the app is built from, in one place. Switch the theme at the top right; the
              “Both themes” section shows them side by side.
            </p>
          </div>

          <ColourSection />
          <TypeSection />
          <SurfacesSection />
          <ButtonsSection />
          <PillsSection />
          <FormsSection />
          <DataSection />
          <KpiSection />
          <ChartsSection />
          <ThemesSection />
          <ApiSection />
        </main>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- helpers */

function Section({ id, title, intro, children }: { id: string; title: string; intro?: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-28">
      <h2 id={`${id}-h`} className="text-h3">
        {title}
      </h2>
      {intro && <p className="mt-2 max-w-2xl text-ui text-fg-2">{intro}</p>}
      <div className="mt-6">{children}</div>
    </section>
  );
}

function Label({ children }: { children: ReactNode }) {
  return <p className="mb-3 text-meta font-medium text-fg-2">{children}</p>;
}

function SampleTag() {
  return <Pill>Sample data</Pill>;
}

/* ----------------------------------------------------------------- colour */

const interfaceTokens = [
  ["--canvas", "Canvas"],
  ["--surface", "Surface"],
  ["--glass", "Glass"],
  ["--ink", "Ink"],
  ["--on-ink", "On ink"],
  ["--text", "Text"],
  ["--text-2", "Text 2"],
  ["--text-3", "Text 3"],
  ["--line", "Line"],
] as const;

const tokenHex: Record<Theme, Record<string, string>> = {
  light: {
    "--canvas": "#E8E9EB",
    "--surface": "#FFFFFF",
    "--glass": "white 62%",
    "--ink": "#0D0D0F",
    "--on-ink": "#FFFFFF",
    "--text": "#0D0D0F",
    "--text-2": "#55595F",
    "--text-3": "#65696F",
    "--line": "#D8DADE",
  },
  dark: {
    "--canvas": "#0B0C0E",
    "--surface": "#151619",
    "--glass": "#16171A 62%",
    "--ink": "#F5F5F6",
    "--on-ink": "#0D0D0F",
    "--text": "#F5F5F6",
    "--text-2": "#A3A7AE",
    "--text-3": "#808389",
    "--line": "#26282C",
  },
};

function Swatch({ color, name, value, className }: { color: string; name: string; value: string; className?: string }) {
  return (
    <div className={cn("flex items-center gap-3", className)}>
      <span
        aria-hidden
        className="size-10 shrink-0 rounded-[12px] shadow-[inset_0_0_0_1px_var(--line)]"
        style={{ background: color }}
      />
      <span className="min-w-0">
        <span className="block text-ui font-medium">{name}</span>
        <span className="block font-mono text-meta text-fg-2">{value}</span>
      </span>
    </div>
  );
}

function ColourSection() {
  return (
    <Section
      id="colour"
      title="Colour"
      intro="The interface stays monochrome. Colour appears only where it carries analytical meaning: charts, change chips, finding labels and data highlights."
    >
      <div className="grid gap-4 md:grid-cols-2">
        {(["light", "dark"] as const).map((t) => (
          <ThemeScope key={t} theme={t} className="rounded-card p-6 shadow-[inset_0_0_0_1px_var(--line)]">
            <Label>{t === "light" ? "Light (default)" : "Dark"}</Label>
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              {interfaceTokens.map(([v, name]) => (
                <Swatch key={v} color={`var(${v})`} name={name} value={tokenHex[t][v]} />
              ))}
            </div>
          </ThemeScope>
        ))}
      </div>

      <Card className="mt-4 grid gap-8 lg:grid-cols-2">
        <div>
          <Label>Categorical series, in order (max 6 per chart, then “Other”)</Label>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            {CATEGORICAL.map((c, i) => (
              <Swatch key={c} color={c} name={`Series ${i + 1}`} value={c} />
            ))}
            <Swatch color={OTHER} name="Other" value={OTHER} />
          </div>
        </div>
        <div className="flex flex-col gap-6">
          <div>
            <Label>Up and down (always with ▲/▼ and a sign)</Label>
            <div className="grid grid-cols-2 gap-4">
              <Swatch color="var(--up)" name="Up" value="#16A34A / #4ADE80" />
              <Swatch color="var(--down)" name="Down" value="#DC2626 / #F87171" />
            </div>
          </div>
          <div>
            <Label>Sequential (heatmaps, intensity)</Label>
            <Ramp colors={SEQUENTIAL} />
          </div>
          <div>
            <Label>Diverging (vs target, mix shift)</Label>
            <Ramp colors={DIVERGING} />
          </div>
        </div>
      </Card>
    </Section>
  );
}

function Ramp({ colors }: { colors: readonly string[] }) {
  return (
    <div>
      <div className="flex h-10 overflow-hidden rounded-[12px] shadow-[inset_0_0_0_1px_var(--line)]">
        {colors.map((c) => (
          <span key={c} className="flex-1" style={{ background: c }} />
        ))}
      </div>
      <div className="mt-2 flex justify-between font-mono text-meta text-fg-2">
        {colors.map((c) => (
          <span key={c}>{c}</span>
        ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------- type */

const typeScale = [
  ["text-display", "72", "Ask before you assume"],
  ["text-h1", "56", "Ask before you assume"],
  ["text-h2", "40", "Before I analyse, I need you to confirm 6 things"],
  ["text-h3", "28", "Executive summary"],
  ["text-h4", "20", "Unusually large values in ‘revenue’"],
  ["text-body", "16", "Very large values can distort totals and averages."],
  ["text-ui", "14", "Removed extra spaces around values in ‘city’ (30 cells)"],
  ["text-meta", "12", "Customers with more than one order"],
] as const;

function TypeSection() {
  return (
    <Section id="type" title="Type" intro="Inter for headings and UI (optical sizing gives the display cut at large sizes), Geist Mono for the analyst log and data. Every number uses tabular figures.">
      <Card className="divide-y divide-line p-0">
        {typeScale.map(([cls, px, sample]) => (
          <div key={cls} className="flex flex-col gap-2 px-6 py-5 md:flex-row md:items-baseline md:gap-8">
            <span className="w-24 shrink-0 font-mono text-meta text-fg-2">{px}px</span>
            <span
              className={cn(
                cls,
                "min-w-0",
                cls === "text-display" && "text-h1 sm:text-display",
                cls === "text-h1" && "text-h2 sm:text-h1",
                ["text-display", "text-h1", "text-h2", "text-h3", "text-h4"].includes(cls) ? "font-display font-semibold" : "",
              )}
            >
              {sample}
            </span>
          </div>
        ))}
        <div className="flex flex-col gap-2 px-6 py-5 md:flex-row md:items-baseline md:gap-8">
          <span className="w-24 shrink-0 font-mono text-meta text-fg-2">Mono 13</span>
          <span className="font-mono text-[13px] text-fg-2">Read ecommerce_orders.csv: 2,427 rows, 12 columns</span>
        </div>
        <div className="flex flex-col gap-2 px-6 py-5 md:flex-row md:items-baseline md:gap-8">
          <span className="w-24 shrink-0 font-mono text-meta text-fg-2">Weights</span>
          <span className="flex flex-wrap gap-6 text-h4">
            <span className="font-normal">Regular 400</span>
            <span className="font-medium">Medium 500</span>
            <span className="font-semibold">Semibold 600</span>
          </span>
        </div>
      </Card>
    </Section>
  );
}

/* --------------------------------------------------------------- surfaces */

function SurfacesSection() {
  return (
    <Section
      id="surfaces"
      title="Surfaces"
      intro="Frosted glass sits on the canvas, solid surfaces hold dense content, and ink cards carry the one thing that matters most on a screen."
    >
      <div className="relative overflow-hidden rounded-shell p-4 sm:p-6">
        {/* A little texture behind the glass so the frosting is visible. */}
        <div aria-hidden className="absolute inset-0">
          <div className="absolute -left-10 top-6 size-56 rounded-full bg-[color-mix(in_srgb,var(--text)_10%,transparent)] blur-2xl" />
          <div className="absolute bottom-0 right-10 size-64 rounded-full bg-[color-mix(in_srgb,var(--text)_8%,transparent)] blur-2xl" />
        </div>
        <div className="relative grid gap-4 md:grid-cols-3">
          <Card>
            <CardHeader eyebrow="Glass" title="Floating panel" />
            <p className="text-ui text-fg-2">62% fill, 24px blur, 140% saturation, 1px inner border, soft shadow. App shell, sidebar, tooltips.</p>
          </Card>
          <Card tone="surface">
            <CardHeader eyebrow="Surface" title="Solid card" />
            <p className="text-ui text-fg-2">Opaque, 1px line. Tables, inputs, answer tiles, anything read closely.</p>
          </Card>
          <Card tone="ink">
            <CardHeader eyebrow="Ink" title="Hero card" />
            <p className="text-ui text-on-ink-2">Black in light mode, inverted in dark. Executive summary, progress, the first chart.</p>
          </Card>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-6 text-meta text-fg-2">
        <span>Radii: shell 32 · cards 24 · inputs 14 · pills full</span>
        <span>Spacing: 8px grid</span>
      </div>
    </Section>
  );
}

/* ---------------------------------------------------------------- buttons */

function ButtonsSection() {
  return (
    <Section id="buttons" title="Buttons" intro="Ink for the one primary action, glass for secondary. Every button presses down to 97% on click.">
      <Card className="flex flex-col gap-8">
        <div>
          <Label>Variants</Label>
          <div className="flex flex-wrap items-center gap-3">
            <Button iconRight={<ArrowRight size={16} strokeWidth={1.5} />}>Confirm and analyse</Button>
            <Button variant="secondary" iconLeft={<Undo2 size={16} strokeWidth={1.5} />}>
              Undo
            </Button>
            <Button variant="ghost">Skip</Button>
            <Button disabled>Disabled</Button>
          </div>
        </div>
        <div>
          <Label>Sizes</Label>
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm">Small 36</Button>
            <Button size="md">Medium 44</Button>
            <Button size="lg">Large 52</Button>
          </div>
        </div>
        <div>
          <Label>Icon buttons (40px circles, 44px hit area)</Label>
          <div className="flex flex-wrap items-center gap-3">
            <IconButton label="Notifications">
              <Bell size={18} strokeWidth={1.5} />
            </IconButton>
            <IconButton label="Settings">
              <Settings size={18} strokeWidth={1.5} />
            </IconButton>
            <IconButton label="Download">
              <Download size={18} strokeWidth={1.5} />
            </IconButton>
            <IconButton label="New analysis" variant="ink">
              <Plus size={18} strokeWidth={1.5} />
            </IconButton>
            <IconButton label="More" variant="ghost">
              <MoreHorizontal size={18} strokeWidth={1.5} />
            </IconButton>
          </div>
        </div>
      </Card>
      <Card tone="ink" className="mt-4 flex flex-wrap items-center gap-3">
        <Label>
          <span className="text-on-ink-2">On ink</span>
        </Label>
        <Button variant="on-ink" iconLeft={<Upload size={16} strokeWidth={1.5} />}>
          Try another file
        </Button>
      </Card>
    </Section>
  );
}

/* ------------------------------------------------------------------ pills */

function PillsSection() {
  return (
    <Section id="pills" title="Pills and labels">
      <Card className="grid gap-8 md:grid-cols-2">
        <div>
          <Label>Stage</Label>
          <div className="flex flex-wrap gap-2">
            <StagePill stage="checking" />
            <StagePill stage="needs_answers" />
            <StagePill stage="analysing" />
            <StagePill stage="ready" />
            <StagePill stage="failed" />
          </div>
        </div>
        <div>
          <Label>Finding labels (focus or hover Hypothesis)</Label>
          <div className="flex flex-wrap gap-2">
            <FindingLabel label="fact" />
            <FindingLabel label="correlation" />
            <FindingLabel label="hypothesis" id="sg" />
          </div>
        </div>
        <div>
          <Label>Change chips (API strings, untouched)</Label>
          <div className="flex flex-wrap gap-2">
            <ChangeChip change="+3.4%" />
            <ChangeChip change="+5.7%" />
            <ChangeChip change="-2.1%" />
          </div>
        </div>
        <div>
          <Label>Neutral, active and count</Label>
          <div className="flex flex-wrap items-center gap-2">
            <Pill>Draft</Pill>
            <Pill active>Revenue</Pill>
            <span className="inline-flex items-center gap-2 text-ui">
              Questions <CountPill>6</CountPill>
            </span>
          </div>
        </div>
        <div>
          <Label>Severity</Label>
          <div className="flex flex-wrap gap-4">
            <SeverityDot severity="high" withLabel />
            <SeverityDot severity="medium" withLabel />
            <SeverityDot severity="low" withLabel />
          </div>
        </div>
      </Card>
    </Section>
  );
}

/* ------------------------------------------------------------------ forms */

const businessTypes = ["E-commerce / D2C", "SaaS", "Retail", "Agency", "Other"];

function FormsSection() {
  const q = firstQuestion;
  const [choice, setChoice] = useState<string | null>(q.recommended_option);
  const [similar, setSimilar] = useState(true);
  const [type, setType] = useState(businessTypes[0]);
  return (
    <Section id="forms" title="Forms and answers" intro="Inputs use the 14px radius. Answer tiles come straight from a real question in the mock file.">
      <div className="grid gap-4 lg:grid-cols-[1fr_1.2fr]">
        <Card className="flex flex-col gap-6">
          <Field label="Project name" htmlFor="sg-name" hint="Only you see this.">
            <Input id="sg-name" placeholder="Ecommerce orders FY26" />
          </Field>
          <div>
            <p className="mb-2 text-ui font-medium">Business type</p>
            <div className="flex flex-wrap gap-2">
              {businessTypes.map((b) => (
                <PillButton key={b} selected={type === b} onClick={() => setType(b)}>
                  {b}
                </PillButton>
              ))}
            </div>
          </div>
          <div>
            <p className="mb-2 text-ui font-medium">Search pill</p>
            <SearchPill placeholder="Search projects" className="max-w-sm" />
          </div>
          <div>
            <p className="mb-3 text-ui font-medium">Segmented progress</p>
            <SegmentedProgress total={6} done={[true, true, false, false, false, false]} current={2} />
          </div>
          <div>
            <p className="mb-3 text-ui font-medium">Loading skeleton</p>
            <div className="flex flex-col gap-2">
              <Skeleton className="h-5 w-2/3" />
              <Skeleton className="h-5 w-1/2" />
            </div>
          </div>
        </Card>

        <Card>
          <div className="mb-1 flex items-center gap-3">
            <SeverityDot severity={q.severity} withLabel />
          </div>
          <h3 className="text-h4">{q.title}</h3>
          <p className="mt-2 text-ui text-fg-2">{q.question}</p>
          <div role="radiogroup" aria-label="Your answer" className="mt-5 flex flex-col gap-3">
            {q.options.map((o, i) => (
              <OptionTile
                key={o.id}
                index={i + 1}
                label={o.label}
                effect={o.effect}
                recommended={o.id === q.recommended_option}
                selected={choice === o.id}
                onSelect={() => setChoice(o.id)}
              />
            ))}
          </div>
          <div className="mt-4">
            <Checkbox id="sg-similar" checked={similar} onChange={setSimilar} label="Apply to 3 similar" />
          </div>
        </Card>
      </div>
    </Section>
  );
}

/* ------------------------------------------------------------------- data */

function DataSection() {
  const p = firstQuestion.preview!;
  const flagged = new Set(p.highlight.map((h) => `${h.row_id}|${h.column}`));
  const ev = mock["GET /projects/{id}/evidence/{id}"] as { columns: string[]; rows: string[][]; note: string };
  return (
    <Section id="data" title="Data tables" intro="Cells the engine is unsure about get an amber 18% fill and a 2px amber left edge. Tables scroll inside their card.">
      <div className="grid gap-4 lg:grid-cols-2">
        <Card tone="surface" className="min-w-0 p-0">
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Rows for this question">
            <table className="w-full text-ui">
              <thead>
                <tr className="text-left text-meta text-fg-2">
                  {p.columns.map((c) => (
                    <th key={c} scope="col" className="px-4 py-3 font-medium">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="font-mono text-[13px] tabular-nums">
                {p.rows.map((r) => (
                  <tr key={r.row_id} className="border-t border-line">
                    {r.cells.map((cell, ci) => (
                      <td key={ci} className={cn("px-4 py-2.5", flagged.has(`${r.row_id}|${p.columns[ci]}`) && "cell-flag")}>
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="border-t border-line px-4 py-3 text-meta text-fg-2">+{p.more_rows} more rows</p>
        </Card>

        <Card tone="surface" className="min-w-0 p-0">
          <p className="px-4 pt-4 text-meta text-fg-2">Evidence · {ev.note || "Rows behind this finding"}</p>
          <div className="mt-2 max-h-72 overflow-auto" tabIndex={0} role="region" aria-label="Evidence rows">
            <table className="w-full whitespace-nowrap text-ui">
              <thead className="sticky top-0 bg-surface">
                <tr className="text-left text-meta text-fg-2">
                  {ev.columns.map((c) => (
                    <th key={c} scope="col" className="px-4 py-3 font-medium">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="font-mono text-[13px] tabular-nums">
                {ev.rows.slice(0, 8).map((r, ri) => (
                  <tr key={ri} className="border-t border-line">
                    {r.map((cell, ci) => (
                      <td key={ci} className="px-4 py-2.5">
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </Section>
  );
}

/* ------------------------------------------------------------------- KPIs */

function KpiSection() {
  const kpis = insights.kpis as Kpi[];
  return (
    <Section id="kpis" title="KPIs and summary" intro="Values, changes and notes are the API's own strings. Sparklines plot the raw trend array.">
      <Card tone="ink" className="p-8">
        <p className="text-meta font-medium uppercase tracking-[0.08em] text-on-ink-2">Executive summary</p>
        <p className="mt-3 max-w-3xl text-h4 font-medium leading-snug">{insights.summary}</p>
        <div className="mt-5 flex flex-wrap gap-2">
          {Object.entries(insights.definitions).map(([k, v]) => (
            <span key={k} className="inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-meta shadow-[inset_0_0_0_1px_var(--ink-line)]">
              <span className="text-on-ink-2">{k.replace(/_/g, " ")}</span>
              <span className="font-medium">{v}</span>
            </span>
          ))}
        </div>
      </Card>
      <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.slice(0, 4).map((k) => (
          <KpiCard key={k.label} kpi={k} />
        ))}
      </div>
      <Card className="mt-4">
        <Label>Finding</Label>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <div className="mb-2 flex items-center gap-2">
              <FindingLabel label={insights.findings[2].label} />
            </div>
            <h3 className="text-h4">{insights.findings[2].title}</h3>
            <p className="mt-1 text-ui text-fg-2">{insights.findings[2].detail}</p>
          </div>
          {insights.findings[2].impact && (
            <p className="shrink-0 font-display text-h3 font-semibold tabular-nums">{insights.findings[2].impact}</p>
          )}
        </div>
        <Button variant="ghost" size="sm" className="-ml-3 mt-3" iconRight={<ArrowRight size={14} strokeWidth={1.5} />}>
          See the data
        </Button>
      </Card>
    </Section>
  );
}

/* ----------------------------------------------------------------- charts */

const sampleMonths = ["Apr", "May", "Jun", "Jul", "Aug", "Sep"];
const sampleChannels = [
  { name: "Paid Search", values: [210, 232, 248, 241, 402, 410] },
  { name: "Organic", values: [180, 176, 190, 205, 214, 220] },
  { name: "Instagram", values: [120, 131, 128, 140, 150, 147] },
];

function ChartsSection() {
  const [rev, orders, , category, channel] = charts;
  return (
    <Section
      id="charts"
      title="Charts"
      intro="Horizontal gridlines only, 12px axis text, glass tooltips with tabular numbers, 6px bar tops, a single 600ms entrance. Hover or tap a chart."
    >
      <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
        <Card tone="ink" className="lg:col-span-2">
          <CardHeader eyebrow="Primary series on ink" title={rev.title} />
          <AreaTrendChart title={rev.title} x={rev.x} series={rev.series[0]} onInk height={280} />
        </Card>

        <Card>
          <CardHeader eyebrow="Primary series" title={rev.title} />
          <AreaTrendChart title={rev.title} x={rev.x} series={rev.series[0]} />
        </Card>

        <Card>
          <CardHeader eyebrow="Bar" title={orders.title} />
          <BarChartBasic title={orders.title} x={orders.x} series={orders.series} />
        </Card>

        <Card>
          <CardHeader eyebrow="Ranked bar, horizontal" title={category.title} />
          <BarChartBasic title={category.title} x={category.x} series={category.series} horizontal height={280} />
        </Card>

        <Card>
          <CardHeader eyebrow="Categorical bar" title={channel.title} />
          <BarChartBasic title={channel.title} x={channel.x} series={channel.series} categorical height={280} />
        </Card>

        <Card>
          <CardHeader eyebrow="Multi-series line" title="Revenue by channel" action={<SampleTag />} />
          <Legend names={sampleChannels.map((s) => s.name)} />
          <div className="mt-3">
            <MultiLineChart title="Revenue by channel, sample" x={sampleMonths} series={sampleChannels} />
          </div>
        </Card>

        <Card>
          <CardHeader eyebrow="Grouped bar" title="Orders by channel" action={<SampleTag />} />
          <Legend names={sampleChannels.map((s) => s.name)} />
          <div className="mt-3">
            <BarChartBasic title="Orders by channel, sample" x={sampleMonths} series={sampleChannels} />
          </div>
        </Card>

        <Card>
          <CardHeader eyebrow="Waterfall" title="What moved revenue" action={<SampleTag />} />
          <WaterfallChart
            title="What moved revenue, sample"
            steps={[
              { label: "Jul", value: 607, kind: "total" },
              { label: "Orders", value: 200, kind: "delta" },
              { label: "Order value", value: 17, kind: "delta" },
              { label: "Returns", value: -24, kind: "delta" },
              { label: "Aug", value: 800, kind: "total" },
            ]}
          />
        </Card>

        <Card>
          <CardHeader eyebrow="Diverging bar" title="Revenue vs target by city" action={<SampleTag />} />
          <DivergingBarChart
            title="Revenue vs target by city, sample"
            rows={[
              { label: "Hyderabad", value: 18, strength: 2 },
              { label: "Pune", value: 7, strength: 1 },
              { label: "Delhi", value: 1, strength: 0 },
              { label: "Mumbai", value: -6, strength: 1 },
              { label: "Bengaluru", value: -15, strength: 2 },
            ]}
          />
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader eyebrow="Heatmap" title="Orders by weekday and hour" action={<SampleTag />} />
          <Heatmap
            title="Orders by weekday and hour, sample"
            rows={["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}
            cols={["8", "10", "12", "14", "16", "18", "20", "22"]}
            levels={[
              [0, 1, 2, 2, 1, 2, 3, 1],
              [0, 1, 2, 3, 2, 2, 3, 1],
              [1, 1, 2, 2, 2, 3, 3, 2],
              [0, 2, 3, 2, 2, 3, 4, 2],
              [1, 2, 3, 3, 2, 3, 4, 3],
              [1, 3, 4, 4, 3, 3, 4, 3],
              [1, 2, 3, 3, 3, 2, 2, 1],
            ]}
            valueLabels={Array.from({ length: 7 }, () => Array.from({ length: 8 }, () => "sample"))}
          />
        </Card>
      </div>
    </Section>
  );
}

/* ----------------------------------------------------------------- themes */

function ThemesSection() {
  const kpi = insights.kpis[1] as Kpi;
  return (
    <Section id="themes" title="Both themes" intro="The same components, forced into each theme.">
      <div className="grid gap-4 md:grid-cols-2">
        {(["light", "dark"] as const).map((t) => (
          <ThemeScope key={t} theme={t} className="flex flex-col gap-4 rounded-shell p-5">
            <div className="flex items-center justify-between">
              <p className="text-ui font-semibold">{t === "light" ? "Light" : "Dark"}</p>
              <StagePill stage="needs_answers" />
            </div>
            <KpiCard kpi={kpi} />
            <div className="flex flex-wrap gap-2">
              <FindingLabel label="fact" />
              <FindingLabel label="correlation" />
              <FindingLabel label="hypothesis" id={`th-${t}`} />
              <ChangeChip change="-2.1%" />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" iconLeft={<Check size={14} strokeWidth={1.5} />}>
                Save and next
              </Button>
              <Button size="sm" variant="secondary">
                Back
              </Button>
            </div>
          </ThemeScope>
        ))}
      </div>
    </Section>
  );
}

/* -------------------------------------------------------------------- API */

function ApiSection() {
  const [status, setStatus] = useState<Status | null>(null);
  const [qs, setQs] = useState<QuestionList | null>(null);
  const [insightsResult, setInsightsResult] = useState<string>("");
  const [busy, setBusy] = useState(false);

  async function load() {
    const [s, q] = await Promise.all([api.getStatus("p_demo"), api.getQuestions("p_demo")]);
    setStatus(s);
    setQs(q);
    try {
      const i = await api.getInsights("p_demo");
      setInsightsResult(`Loaded: ${i.kpis.length} KPIs, ${i.findings.length} findings`);
    } catch (e) {
      setInsightsResult(e instanceof ApiError ? e.message : "Something went wrong.");
    }
  }

  useEffect(() => {
    resetMock("needs_answers");
    void load();
  }, []);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    try {
      await fn();
      await load();
    } finally {
      setBusy(false);
    }
  }

  const next = qs?.questions.find((q) => !q.answer);

  return (
    <Section
      id="api"
      title="API and mock mode"
      intro="Every call goes through src/lib/api.ts. In demo mode it answers from the mock file and keeps answers, undo and confirm in memory."
    >
      <Card className="grid gap-6 md:grid-cols-[1fr_auto] md:items-start">
        <dl className="grid gap-4 text-ui sm:grid-cols-3">
          <div>
            <dt className="text-meta text-fg-2">Stage</dt>
            <dd className="mt-1">{status ? <StagePill stage={status.stage} /> : <Skeleton className="h-7 w-28" />}</dd>
          </div>
          <div>
            <dt className="text-meta text-fg-2">Answered</dt>
            <dd className="mt-1 font-medium tabular-nums">{qs ? `${qs.questions.filter((q) => q.answer).length} of ${qs.total}` : "…"}</dd>
          </div>
          <div className="sm:col-span-3">
            <dt className="text-meta text-fg-2">Status message</dt>
            <dd className="mt-1">{status?.message ?? "…"}</dd>
          </div>
          <div className="sm:col-span-3">
            <dt className="text-meta text-fg-2">Insights call</dt>
            <dd className="mt-1">{insightsResult || "…"}</dd>
          </div>
        </dl>
        <div className="flex flex-wrap gap-2 md:flex-col">
          <Button
            variant="secondary"
            disabled={busy || !next}
            onClick={() => run(() => api.answerQuestion("p_demo", next!.id, { option_id: next!.recommended_option ?? next!.options[0].id, apply_to_similar: false }))}
          >
            Answer next question
          </Button>
          <Button disabled={busy || status?.stage !== "needs_answers"} onClick={() => run(() => api.confirm("p_demo"))}>
            Confirm and analyse
          </Button>
          <Button variant="ghost" disabled={busy} onClick={() => run(async () => resetMock("needs_answers"))}>
            Reset demo
          </Button>
        </div>
      </Card>
    </Section>
  );
}
