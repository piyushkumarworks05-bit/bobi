"use client";

import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";
import { Check, Search } from "lucide-react";
import { cn } from "@/lib/cn";

const field =
  "h-12 w-full rounded-input bg-surface px-4 text-body text-fg placeholder:text-fg-3 shadow-[inset_0_0_0_1px_var(--line)] " +
  "transition-[box-shadow] duration-[160ms] ease-[var(--ease)] hover:shadow-[inset_0_0_0_1px_var(--text-3)] " +
  "focus-visible:outline-none focus-visible:shadow-[inset_0_0_0_2px_var(--focus)]";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input(
  { className, ...rest },
  ref,
) {
  return <input ref={ref} className={cn(field, className)} {...rest} />;
});

export function Field({ label, hint, htmlFor, children }: { label: string; hint?: string; htmlFor: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={htmlFor} className="text-ui font-medium text-fg">
        {label}
      </label>
      {children}
      {hint && <p className="text-meta text-fg-2">{hint}</p>}
    </div>
  );
}

/** Search pill (visual only; the app top bar uses its own project search). */
export function SearchPill({ placeholder = "Search", className }: { placeholder?: string; className?: string }) {
  return (
    <label className={cn("glass flex h-10 items-center gap-2 rounded-full px-4 text-ui text-fg-2", className)}>
      <Search aria-hidden size={16} strokeWidth={1.5} />
      <span className="sr-only">{placeholder}</span>
      <input
        type="search"
        placeholder={placeholder}
        className="w-full min-w-0 bg-transparent text-fg placeholder:text-fg-3 focus-visible:outline-none"
      />
    </label>
  );
}

export function Checkbox({
  checked,
  onChange,
  label,
  id,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: ReactNode;
  id: string;
}) {
  return (
    <label htmlFor={id} className="inline-flex min-h-11 cursor-pointer items-center gap-3 text-ui text-fg">
      <span className="relative inline-flex">
        <input
          id={id}
          type="checkbox"
          checked={checked}
          onChange={(e) => onChange(e.target.checked)}
          className="peer size-5 cursor-pointer appearance-none rounded-[6px] bg-surface shadow-[inset_0_0_0_1.5px_var(--text-3)] transition-[background-color,box-shadow] duration-[160ms] checked:bg-ink checked:shadow-none"
        />
        <Check
          aria-hidden
          size={14}
          strokeWidth={2.5}
          className="pointer-events-none absolute inset-0 m-auto text-on-ink opacity-0 transition-opacity duration-[160ms] peer-checked:opacity-100"
        />
      </span>
      {label}
    </label>
  );
}

/** Answer tile. Selected = ink border. Used as a radio inside a radiogroup. */
export function OptionTile({
  label,
  effect,
  selected,
  recommended,
  index,
  onSelect,
}: {
  label: string;
  effect: string;
  selected: boolean;
  recommended?: boolean;
  index?: number;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      className={cn(
        "flex w-full items-start gap-4 rounded-[18px] bg-surface p-4 text-left",
        "transition-[transform,box-shadow] duration-[160ms] ease-[var(--ease)] active:scale-[0.99]",
        selected
          ? "shadow-[inset_0_0_0_2px_var(--ink)]"
          : "shadow-[inset_0_0_0_1px_var(--line)] hover:shadow-[inset_0_0_0_1px_var(--text-3)]",
      )}
    >
      {index !== undefined && (
        <kbd
          className={cn(
            "mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-full font-mono text-meta",
            selected ? "bg-ink text-on-ink" : "text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]",
          )}
        >
          {index}
        </kbd>
      )}
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-2 text-ui font-medium text-fg">
          {label}
          {recommended && (
            <span className="inline-flex h-5 items-center rounded-full bg-ink px-2 text-[11px] font-semibold text-on-ink">
              Recommended
            </span>
          )}
        </span>
        <span className="mt-1 block text-meta text-fg-2">{effect}</span>
      </span>
    </button>
  );
}

/** Segmented progress: one segment per question; filled = answered, darker grey = current. */
export function SegmentedProgress({ total, done, current }: { total: number; done: boolean[]; current?: number }) {
  const count = done.filter(Boolean).length;
  return (
    <div
      className="flex w-full gap-1.5"
      role="progressbar"
      aria-label={`${count} of ${total} answered`}
      aria-valuemin={0}
      aria-valuemax={total}
      aria-valuenow={count}
    >
      {Array.from({ length: total }, (_, i) => (
        <span
          key={i}
          className={cn(
            "h-1.5 flex-1 rounded-full transition-[background-color] duration-[200ms]",
            done[i] ? "bg-ink" : current === i ? "bg-fg-3" : "bg-line",
          )}
        />
      ))}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div aria-hidden className={cn("animate-pulse rounded-[14px] bg-[color-mix(in_srgb,var(--text)_7%,transparent)]", className)} />
  );
}
