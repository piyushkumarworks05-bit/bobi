import { FileSpreadsheet, Sparkles } from "lucide-react";
import { DataTable } from "@/components/app/DataTable";
import { ChangeChip, FindingLabel, SeverityDot } from "@/components/ui/Pill";
import { cn } from "@/lib/cn";
import { autoChanges, factMove, hypothesis, kpiMonth, kpiTotal, qReturns, qRevenue, readLine, revenueByCategory } from "./data";
import { PinnedSteps } from "./PinnedSteps";
import { MiniBars, Spark } from "./Spark";
import { SectionHead } from "./Section";

const frame = "surface w-full max-w-[600px] rounded-card p-5 shadow-[0_0_0_1px_var(--line),0_30px_80px_-30px_rgba(0,0,0,0.3)] sm:p-6";

function MessyTable() {
  const p = qRevenue.preview!;
  const keys = new Set(p.highlight.map((h) => `${h.row_id}|${h.column}`));
  return (
    <div className={frame}>
      <div className="flex items-center gap-3">
        <span className="inline-flex size-10 items-center justify-center rounded-[12px] bg-[color-mix(in_srgb,var(--text)_6%,transparent)]">
          <FileSpreadsheet aria-hidden size={18} strokeWidth={1.5} />
        </span>
        <div className="min-w-0">
          <p className="truncate text-ui font-semibold text-fg">ecommerce_orders.csv</p>
          <p className="truncate text-meta text-fg-2">{readLine}</p>
        </div>
      </div>
      <DataTable
        className="mt-5"
        columns={p.columns}
        rows={p.rows.map((r) => r.cells)}
        flagged={(r, c) => keys.has(`${p.rows[r]?.row_id}|${c}`)}
        caption="Rows BOBI is unsure about"
      />
      <p className="mt-2 text-meta text-fg-2">+{p.more_rows} more rows flagged</p>
      <ul className="mt-5 flex flex-col gap-2 border-t border-line pt-4">
        {autoChanges.slice(0, 2).map((c) => (
          <li key={c.id} className="flex items-start gap-2 text-meta text-fg-2">
            <Sparkles aria-hidden size={13} strokeWidth={1.75} className="mt-0.5 shrink-0 text-fg" />
            {c.text}
          </li>
        ))}
      </ul>
    </div>
  );
}

function QuestionVisual() {
  const q = qReturns;
  return (
    <div className={frame}>
      <div className="flex items-center justify-between gap-3">
        <span className="text-meta font-medium text-fg-2">One of a few questions</span>
        <SeverityDot severity={q.severity} withLabel />
      </div>
      <p className="mt-4 text-h4 font-semibold text-fg">{q.title}</p>
      <p className="mt-2 text-ui text-fg-2">
        <span className="font-semibold text-fg">Why it matters:</span> {q.why}
      </p>
      <ul className="mt-5 flex flex-col gap-2.5">
        {q.options.map((o, i) => {
          const rec = o.id === q.recommended_option;
          return (
            <li
              key={o.id}
              className={cn(
                "flex items-start gap-4 rounded-[18px] bg-surface p-4",
                rec ? "shadow-[inset_0_0_0_2px_var(--ink)]" : "shadow-[inset_0_0_0_1px_var(--line)]",
              )}
            >
              <span
                className={cn(
                  "mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-full font-mono text-meta",
                  rec ? "bg-ink text-on-ink" : "text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]",
                )}
              >
                {i + 1}
              </span>
              <span className="min-w-0">
                <span className="flex flex-wrap items-center gap-2 text-ui font-medium text-fg">
                  {o.label}
                  {rec && (
                    <span className="inline-flex h-5 items-center rounded-full bg-ink px-2 text-[11px] font-semibold text-on-ink">
                      Recommended
                    </span>
                  )}
                </span>
                <span className="mt-1 block text-meta text-fg-2">{o.effect}</span>
              </span>
            </li>
          );
        })}
      </ul>
      <p className="mt-5 text-meta text-fg-2">Nothing changes until you confirm. Your original file is always kept.</p>
    </div>
  );
}

function InsightsVisual() {
  return (
    <div className={cn(frame, "flex flex-col gap-4")}>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="ink rounded-[20px] p-4">
          <p className="text-meta font-medium text-on-ink-2">{kpiTotal.label}</p>
          <p className="mt-1 text-h3 font-semibold tabular-nums">{kpiTotal.value}</p>
          <Spark values={kpiTotal.trend} label={`${kpiTotal.label} trend`} color="var(--indigo-on-ink)" className="mt-2 h-10" />
        </div>
        <div className="rounded-[20px] p-4 shadow-[inset_0_0_0_1px_var(--line)]">
          <div className="flex items-start justify-between gap-2">
            <p className="text-meta font-medium text-fg-2">{kpiMonth.label}</p>
            <ChangeChip change={kpiMonth.change} />
          </div>
          <p className="mt-1 text-h3 font-semibold tabular-nums text-fg">{kpiMonth.value}</p>
          <MiniBars
            values={revenueByCategory.series[0].values}
            label="Revenue by category"
            className="mt-2 h-10"
            colors={["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)", "var(--series-5)", "var(--series-6)"]}
          />
        </div>
      </div>
      <div className="rounded-[20px] p-4 shadow-[inset_0_0_0_1px_var(--line)]">
        <div className="flex items-center justify-between gap-3">
          <FindingLabel label={factMove.label} />
          {factMove.impact && <span className="text-ui font-semibold tabular-nums text-fg">{factMove.impact}</span>}
        </div>
        <p className="mt-3 text-ui font-semibold text-fg">{factMove.title}</p>
        <p className="mt-1 text-meta text-fg-2">{factMove.detail}</p>
      </div>
      <div className="flex items-start gap-3 rounded-[20px] p-4 shadow-[inset_0_0_0_1px_var(--line)]">
        <span className="inline-flex h-7 shrink-0 items-center rounded-full border-[1.5px] border-dashed border-amber px-3 text-meta font-medium text-fg">
          Hypothesis
        </span>
        <p className="text-meta text-fg-2">{hypothesis.title}</p>
      </div>
    </div>
  );
}

export function HowItWorks() {
  return (
    <section id="how" aria-labelledby="how-title" className="scroll-mt-24 py-24 lg:py-0">
      <div className="mx-auto max-w-[1200px] px-5 sm:px-8 lg:pt-32">
        <SectionHead
          id="how-title"
          eyebrow="How it works"
          title="Upload. Confirm. Understand."
          lede="Three steps, and you stay in charge of the one that matters: deciding what your data means."
        />
      </div>
      <div className="mt-14 lg:mt-0">
        <PinnedSteps
          steps={[
            {
              n: "01",
              title: "Upload your file as it is",
              body: "Drop in a CSV, Excel or JSON file. BOBI reads every row, tidies only the safe things like stray spaces, and flags anything it isn't sure about.",
              visual: <MessyTable />,
            },
            {
              n: "02",
              title: "Confirm what it can't know",
              body: "You get a short list of plain questions, each with the rows behind it. Pick an answer or skip. Nothing changes until you confirm.",
              visual: <QuestionVisual />,
            },
            {
              n: "03",
              title: "Understand what moved and why",
              body: "BOBI analyses the verified data and explains what changed, labelled Fact, Correlation or Hypothesis, with every number traced to its rows.",
              visual: <InsightsVisual />,
            },
          ]}
        />
      </div>
    </section>
  );
}
