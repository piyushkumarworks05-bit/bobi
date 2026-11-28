"use client";

import { useEffect, useState } from "react";
import { cn } from "@/lib/cn";
import { SeverityDot } from "@/components/ui/Pill";
import type { AuthQuestion } from "@/components/landing/data";

const EVERY = 5200; // ms

/**
 * Real engine questions, one at a time. Pauses on hover or focus and while the tab is hidden;
 * with reduced motion it never advances on its own (the dots still switch it).
 */
export function QuestionRotator({ questions, total }: { questions: AuthQuestion[]; total: number }) {
  const [i, setI] = useState(0);
  const [paused, setPaused] = useState(false);
  const [reduced, setReduced] = useState(false);

  useEffect(() => setReduced(window.matchMedia("(prefers-reduced-motion: reduce)").matches), []);

  useEffect(() => {
    if (paused || reduced || questions.length < 2) return;
    const t = window.setInterval(() => {
      if (document.visibilityState === "visible") setI((n) => (n + 1) % questions.length);
    }, EVERY);
    return () => window.clearInterval(t);
  }, [paused, reduced, questions.length]);

  return (
    <div
      onPointerEnter={() => setPaused(true)}
      onPointerLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <div className="grid">
        {questions.map((q, n) => {
          const on = n === i;
          return (
            <article
              key={q.id}
              aria-hidden={!on}
              className={cn(
                "surface col-start-1 row-start-1 self-center rounded-card p-6 shadow-[0_0_0_1px_var(--line),0_24px_60px_-30px_rgba(0,0,0,0.35)]",
                "transition-[opacity,transform,filter] duration-[480ms] ease-[var(--ease)]",
                on ? "opacity-100" : "pointer-events-none translate-y-2 opacity-0 blur-[2px]",
              )}
            >
              <div className="flex items-center justify-between gap-3">
                <span className="text-meta font-medium text-fg-2 tabular-nums">
                  Question {q.n} of {total}
                </span>
                <SeverityDot severity={q.severity} withLabel />
              </div>
              <p className="mt-3 text-[19px] font-semibold leading-snug tracking-[-0.01em] text-pretty text-fg">{q.question}</p>
              <p className="mt-2 text-ui text-fg-2">{q.why}</p>
              <ul className="mt-5 flex flex-col gap-2">
                {q.options.map((o) => {
                  const rec = o.id === q.recommended_option;
                  return (
                    <li
                      key={o.id}
                      className={cn(
                        "flex min-h-11 items-center justify-between gap-3 rounded-[14px] px-4 py-2.5 text-ui",
                        rec ? "bg-ink font-medium text-on-ink" : "text-fg shadow-[inset_0_0_0_1px_var(--line)]",
                      )}
                    >
                      <span>{o.label}</span>
                      {rec && <span className="shrink-0 text-meta text-on-ink-2">Recommended</span>}
                    </li>
                  );
                })}
              </ul>
            </article>
          );
        })}
      </div>
      {questions.length > 1 && (
        <div className="mt-4 flex justify-center gap-1" role="group" aria-label="Choose an example question">
          {questions.map((q, n) => (
            <button
              key={q.id}
              type="button"
              onClick={() => setI(n)}
              aria-label={`Show example ${n + 1}`}
              aria-pressed={n === i}
              className="group inline-flex size-11 items-center justify-center rounded-full"
            >
              <span
                aria-hidden
                className={cn(
                  "h-1.5 rounded-full transition-[width,background-color] duration-[240ms] ease-[var(--ease)]",
                  n === i ? "w-6 bg-fg" : "w-1.5 bg-fg-3 group-hover:bg-fg-2",
                )}
              />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
