"use client";

import { useEffect, useRef } from "react";
import { Check } from "lucide-react";
import type { Status } from "@/lib/api";
import type { Stage } from "@/lib/stage";
import { cn } from "@/lib/cn";
import { Skeleton } from "@/components/ui/Form";

const STEPS = ["Check", "Confirm", "Analyse"] as const;

function stepIndex(stage: Stage) {
  if (stage === "empty" || stage === "checking") return 0;
  if (stage === "needs_answers") return 1;
  if (stage === "ready") return 3;
  return 2;
}

/** Black hero with the engine's progress, the analyst log, and the three steps. */
export function ProgressView({ status, filename }: { status: Status | null; filename?: string }) {
  const logRef = useRef<HTMLOListElement>(null);
  const count = status?.log.length ?? 0;

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [count]);

  if (!status) {
    return (
      <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]" aria-busy="true">
        <Skeleton className="h-72 rounded-card" />
        <Skeleton className="h-72 rounded-card" />
      </div>
    );
  }

  const current = stepIndex(status.stage);
  const pct = Math.max(0, Math.min(100, status.progress));

  return (
    <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
      <section className="ink rise flex min-h-72 flex-col justify-between gap-10 rounded-card p-8" aria-labelledby="progress-title">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p id="progress-title" className="text-ui font-medium text-on-ink-2">
              {filename ? `Working on ${filename}` : "Working on your file"}
            </p>
            <ol className="mt-4 flex flex-wrap items-center gap-2" aria-label="Steps">
              {STEPS.map((s, i) => (
                <li key={s} className="flex items-center gap-2">
                  <span
                    aria-current={i === current ? "step" : undefined}
                    className={cn(
                      "inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-meta font-semibold",
                      i < current && "bg-[color-mix(in_srgb,var(--on-ink)_14%,transparent)] text-on-ink",
                      i === current && "bg-on-ink text-ink",
                      i > current && "text-on-ink-2 shadow-[inset_0_0_0_1px_var(--ink-line)]",
                    )}
                  >
                    {i < current && <Check aria-hidden size={12} strokeWidth={2.5} />}
                    {s}
                  </span>
                  {i < STEPS.length - 1 && <span aria-hidden className="h-px w-4 bg-[var(--ink-line)]" />}
                </li>
              ))}
            </ol>
          </div>
        </div>
        <div>
          <p className="font-display text-[clamp(64px,9vw,112px)] leading-none font-semibold tracking-[-0.04em] tabular-nums">
            {status.progress}%
          </p>
          <div
            className="mt-6 h-1.5 w-full overflow-hidden rounded-full bg-[var(--ink-line)]"
            role="progressbar"
            aria-label="Progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
          >
            <div
              className="h-full origin-left rounded-full bg-on-ink transition-transform duration-[600ms] ease-[var(--ease)]"
              style={{ transform: `scaleX(${pct / 100})` }}
            />
          </div>
          <p className="mt-4 text-body text-on-ink" aria-live="polite">
            {status.message}
          </p>
        </div>
      </section>

      <section className="surface rise flex min-h-72 flex-col rounded-card p-6 [--i:1]" aria-labelledby="log-title">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="log-title" className="text-h4 font-semibold">
            Analyst log
          </h2>
          {status.stage !== "ready" && status.stage !== "failed" && (
            <span className="inline-flex items-center gap-2 text-meta text-fg-2">
              <span aria-hidden className="size-1.5 animate-pulse rounded-full bg-fg-2" />
              Live
            </span>
          )}
        </div>
        <ol ref={logRef} className="flex max-h-80 flex-1 flex-col gap-2.5 overflow-auto font-mono text-meta leading-relaxed">
          {status.log.map((line, i) => (
            <li key={`${i}-${line}`} className="rise flex gap-3 text-fg" style={{ ["--i" as string]: 0 }}>
              <span aria-hidden className="w-5 shrink-0 text-right text-fg-3 tabular-nums">
                {i + 1}
              </span>
              <span className="min-w-0">{line}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
