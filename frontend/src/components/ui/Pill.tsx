import type { HTMLAttributes, ReactNode } from "react";
import type { FindingLabel as FindingLabelKind, Severity } from "@/lib/api";
import { STAGE_LABEL, type Stage } from "@/lib/stage";
import { cn } from "@/lib/cn";
import { Tooltip } from "./Tooltip";

const pillBase = "inline-flex h-7 items-center gap-1.5 whitespace-nowrap rounded-full px-3 text-meta font-medium";

/** Neutral pill. `active` = ink fill (selected filter, current step). */
export function Pill({ active, className, ...rest }: HTMLAttributes<HTMLSpanElement> & { active?: boolean }) {
  return (
    <span
      className={cn(pillBase, active ? "bg-ink text-on-ink" : "text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]", className)}
      {...rest}
    />
  );
}

/** Selectable pill (business type, filters). */
export function PillButton({
  selected,
  className,
  children,
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { selected?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      className={cn(
        "inline-flex h-10 items-center gap-2 whitespace-nowrap rounded-full px-4 text-ui font-medium",
        "transition-[transform,background-color,color,box-shadow] duration-[160ms] ease-[var(--ease)] active:scale-[0.97]",
        selected
          ? "bg-ink text-on-ink"
          : "text-fg-2 shadow-[inset_0_0_0_1px_var(--line)] hover:text-fg hover:shadow-[inset_0_0_0_1px_var(--text-3)]",
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

/** Black count pill, e.g. open questions in the sidebar. */
export function CountPill({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-ink px-1.5 text-[11px] font-semibold text-on-ink",
        className,
      )}
    >
      {children}
    </span>
  );
}

const stageDot: Record<Stage, string> = {
  empty: "bg-fg-3",
  checking: "bg-fg-3 animate-pulse",
  applying: "bg-fg-3 animate-pulse",
  analysing: "bg-fg-3 animate-pulse",
  needs_answers: "bg-amber",
  ready: "bg-up",
  failed: "bg-down",
};

export function StagePill({ stage, className }: { stage: Stage; className?: string }) {
  return (
    <span className={cn(pillBase, "glass text-fg", className)}>
      <span aria-hidden className={cn("size-1.5 rounded-full", stageDot[stage])} />
      {STAGE_LABEL[stage]}
    </span>
  );
}

const HYPOTHESIS_TIP = "A possible explanation to confirm with your team, not a proven cause";

/**
 * Fact = indigo solid; Correlation = teal outline; Hypothesis = amber dashed outline + tooltip.
 * Outline pills keep body-coloured text so the label passes 4.5:1 in both themes.
 */
export function FindingLabel({ label, id }: { label: FindingLabelKind; id?: string }) {
  if (label === "fact") {
    return <span className={cn(pillBase, "bg-indigo text-white")}>Fact</span>;
  }
  if (label === "correlation") {
    return (
      <span className={cn(pillBase, "text-fg shadow-[inset_0_0_0_1.5px_var(--teal)]")}>
        <span aria-hidden className="size-1.5 rounded-full bg-teal" />
        Correlation
      </span>
    );
  }
  const tipId = `tip-${id ?? "hypothesis"}`;
  return (
    <Tooltip text={HYPOTHESIS_TIP} id={tipId}>
      <span
        tabIndex={0}
        aria-describedby={tipId}
        className={cn(pillBase, "cursor-help border-[1.5px] border-dashed border-amber text-fg")}
      >
        Hypothesis
      </span>
    </Tooltip>
  );
}

/**
 * Change chip for an API string such as "+3.4%" or "-2.1%". The string is shown untouched;
 * only its leading sign picks the colour and arrow. Never colour alone: ▲/▼ plus the sign.
 */
export function ChangeChip({ change, onInk }: { change: string | null; onInk?: boolean }) {
  if (!change) return null;
  const s = change.trim();
  const dir = s.startsWith("+") ? "up" : s.startsWith("-") || s.startsWith("−") ? "down" : "flat";
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1 rounded-full px-2 text-meta font-semibold tabular-nums",
        dir === "up" && "bg-[color-mix(in_srgb,var(--up)_16%,transparent)]",
        dir === "down" && "bg-[color-mix(in_srgb,var(--down)_16%,transparent)]",
        dir === "flat" && "shadow-[inset_0_0_0_1px_var(--line)]",
        onInk ? "text-on-ink" : "text-fg",
      )}
    >
      {dir !== "flat" && (
        <span aria-hidden className={cn("text-[9px]", dir === "up" ? "text-up" : "text-down")}>
          {dir === "up" ? "▲" : "▼"}
        </span>
      )}
      {s}
    </span>
  );
}

const severityText: Record<Severity, string> = { high: "High impact", medium: "Medium impact", low: "Low impact" };

/** Severity dot for the question list. Lightness differs, so it reads in greyscale too. */
export function SeverityDot({ severity, withLabel }: { severity: Severity; withLabel?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-meta text-fg-2">
      <span
        aria-hidden
        className={cn(
          "size-2 rounded-full",
          severity === "high" && "bg-down",
          severity === "medium" && "bg-amber",
          severity === "low" && "bg-fg-3",
        )}
      />
      {withLabel ? severityText[severity] : <span className="sr-only">{severityText[severity]}</span>}
    </span>
  );
}
