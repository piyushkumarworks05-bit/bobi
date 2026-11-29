import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * CSS-only tooltip. Opens on hover after a short delay and immediately on keyboard focus.
 * The trigger must be focusable; the text is also exposed via aria-describedby.
 */
export function Tooltip({ text, id, children, className }: { text: string; id: string; children: ReactNode; className?: string }) {
  return (
    <span className={cn("group/tt relative inline-flex", className)}>
      {children}
      <span
        role="tooltip"
        id={id}
        className={cn(
          "glass pointer-events-none absolute bottom-[calc(100%+8px)] left-1/2 z-20 w-max max-w-52 sm:max-w-64 -translate-x-1/2 rounded-[14px] px-3 py-2",
          "text-meta font-normal text-fg opacity-0 transition-[opacity,transform] duration-[160ms] ease-[var(--ease)]",
          "translate-y-1 group-hover/tt:translate-y-0 group-hover/tt:opacity-100 group-hover/tt:delay-300",
          "group-focus-within/tt:translate-y-0 group-focus-within/tt:opacity-100",
        )}
      >
        {text}
      </span>
    </span>
  );
}
