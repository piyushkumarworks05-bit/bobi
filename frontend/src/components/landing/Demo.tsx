"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowLeft, ArrowRight, Check, RotateCcw } from "lucide-react";
import { DataTable } from "@/components/app/DataTable";
import { OptionTile } from "@/components/ui/Form";
import { ChangeChip, SeverityDot } from "@/components/ui/Pill";
import { cn } from "@/lib/cn";
import type { DemoStep } from "./data";
import { ctaPrimary } from "./cta";
import { Spark } from "./Spark";

type Choice = { kind: "option"; id: string } | { kind: "skip" };

/**
 * Section 4: the real question card on sample data. Three answers unlock three KPIs.
 * Figures are the engine's own strings for the sample's recommended answer; any other answer
 * shows that option's effect text instead of an invented number.
 */
export function Demo({ steps }: { steps: DemoStep[] }) {
  const [current, setCurrent] = useState(0);
  const [choices, setChoices] = useState<(Choice | undefined)[]>(() => steps.map(() => undefined));
  const done = choices.every(Boolean);
  const step = steps[current];
  const q = step.question;
  const picked = choices[current];

  const choose = (c: Choice) => {
    setChoices((prev) => prev.map((x, i) => (i === current ? c : x)));
    if (current < steps.length - 1) setCurrent(current + 1);
  };
  const reset = () => {
    setChoices(steps.map(() => undefined));
    setCurrent(0);
  };

  const p = q.preview;
  const keys = new Set(p?.highlight.map((h) => `${h.row_id}|${h.column}`));
  const rows = p?.rows.slice(0, 3) ?? [];

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
      {/* Question card */}
      <div className="surface rounded-shell p-5 sm:p-7">
        <div className="flex items-center justify-between gap-3">
          <p className="text-meta font-medium text-fg-2" aria-live="polite">
            {done ? "All three answered" : `Question ${current + 1} of ${steps.length}`}
          </p>
          <div className="flex gap-1.5" aria-hidden>
            {steps.map((_, i) => (
              <span
                key={i}
                className={cn(
                  "h-1.5 w-8 rounded-full transition-colors duration-200",
                  choices[i] ? "bg-ink" : i === current ? "bg-fg-3" : "bg-line",
                )}
              />
            ))}
          </div>
        </div>

        <div key={current} className="rise mt-6">
          <div className="flex flex-wrap items-center gap-3">
            <SeverityDot severity={q.severity} withLabel />
          </div>
          <h3 id="demo-q" className="mt-3 text-h4 font-semibold text-fg">
            {q.title}
          </h3>
          <p className="mt-2 text-ui text-fg">{q.question}</p>
          <p className="mt-2 max-w-[62ch] text-ui text-fg-2">
            <span className="font-semibold text-fg">Why it matters:</span> {q.why}
          </p>

          {p && rows.length > 0 && (
            <DataTable
              className="mt-5"
              columns={p.columns}
              rows={rows.map((r) => r.cells)}
              flagged={(r, c) => keys.has(`${rows[r]?.row_id}|${c}`)}
              caption="The rows behind this question"
            />
          )}

          <div role="radiogroup" aria-labelledby="demo-q" className="mt-5 flex flex-col gap-2.5">
            {q.options.map((o, i) => (
              <OptionTile
                key={o.id}
                index={i + 1}
                label={o.label}
                effect={o.effect}
                recommended={o.id === q.recommended_option}
                selected={picked?.kind === "option" && picked.id === o.id}
                onSelect={() => choose({ kind: "option", id: o.id })}
              />
            ))}
          </div>

          <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => setCurrent(Math.max(0, current - 1))}
              disabled={current === 0}
              className="inline-flex h-11 items-center gap-2 rounded-full px-4 text-ui font-medium text-fg-2 transition-colors hover:text-fg disabled:opacity-40"
            >
              <ArrowLeft aria-hidden size={16} strokeWidth={1.75} /> Back
            </button>
            <button
              type="button"
              onClick={() => choose({ kind: "skip" })}
              className={cn(
                "inline-flex h-11 items-center rounded-full px-5 text-ui font-medium transition-[box-shadow,color] duration-[160ms]",
                picked?.kind === "skip"
                  ? "text-fg shadow-[inset_0_0_0_2px_var(--ink)]"
                  : "text-fg-2 shadow-[inset_0_0_0_1px_var(--line)] hover:text-fg",
              )}
            >
              I don&apos;t know, skip
            </button>
          </div>
        </div>
      </div>

      {/* Results */}
      <div className="flex flex-col gap-3">
        <p className="px-1 text-meta font-medium text-fg-2">Your results update as you answer</p>
        {steps.map((s, i) => (
          <ResultTile key={s.kpi.label} step={s} choice={choices[i]} />
        ))}
        <div className={cn("surface mt-auto rounded-card p-5 transition-opacity duration-300", done ? "opacity-100" : "opacity-60")}>
          <p className="text-ui font-semibold text-fg">
            {done ? "That's the whole idea." : "Answer all three to finish."}
          </p>
          <p className="mt-1 text-meta text-fg-2">
            Every figure waits for you. In your own project, nothing is calculated until you confirm.
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Link href="/sign-up" className={ctaPrimary}>
              Do this with your own data <ArrowRight aria-hidden size={18} strokeWidth={1.75} />
            </Link>
            {choices.some(Boolean) && (
              <button
                type="button"
                onClick={reset}
                className="inline-flex h-11 items-center gap-2 rounded-full px-4 text-ui font-medium text-fg-2 hover:text-fg"
              >
                <RotateCcw aria-hidden size={15} strokeWidth={1.75} /> Start over
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function ResultTile({ step, choice }: { step: DemoStep; choice?: Choice }) {
  const { kpi, question } = step;
  const isRec = choice?.kind === "option" && choice.id === question.recommended_option;
  const other = choice?.kind === "option" && !isRec ? question.options.find((o) => o.id === choice.id) : undefined;

  return (
    <div
      aria-live="polite"
      className={cn(
        "rounded-card p-5 transition-[background-color,box-shadow] duration-300",
        isRec ? "ink" : "surface",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <p className={cn("text-ui font-medium", isRec ? "text-on-ink-2" : "text-fg-2")}>{kpi.label}</p>
        {isRec ? (
          <ChangeChip change={kpi.change} onInk />
        ) : (
          <span className="text-meta font-medium text-fg-3">{choice ? "" : "Needs your answer"}</span>
        )}
      </div>

      {!choice && (
        <p className="mt-2 text-h3 font-semibold text-fg-3" aria-label="Not calculated yet">
          ···
        </p>
      )}

      {isRec && (
        <div className="rise flex items-end justify-between gap-4">
          <p className="mt-1 text-h3 font-semibold tabular-nums">{kpi.value}</p>
          <Spark values={kpi.trend} label={`${kpi.label} trend`} color="var(--indigo-on-ink)" className="h-10 w-28" width={112} height={40} />
        </div>
      )}
      {isRec && (step.note || kpi.note) && (
        <p className="mt-2 flex items-start gap-1.5 text-meta text-on-ink-2">
          <Check aria-hidden size={13} strokeWidth={2} className="mt-0.5 shrink-0" />
          {step.note ?? kpi.note}
        </p>
      )}

      {other && (
        <div className="rise mt-2">
          <p className="text-ui font-medium text-fg">{other.effect}</p>
          <p className="mt-1 text-meta text-fg-2">
            In your own project, BOBI recalculates this from your rows. This sample shows the figure for the recommended
            answer.
          </p>
        </div>
      )}

      {choice?.kind === "skip" && (
        <p className="rise mt-2 text-ui text-fg-2">Skipped, so results that depend on it are marked.</p>
      )}
    </div>
  );
}
