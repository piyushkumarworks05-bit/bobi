import { cn } from "@/lib/cn";

/** Same mark as the app sidebar: three bars on an ink tile. */
export function Logo({ className }: { className?: string }) {
  return (
    <span aria-hidden className={cn("inline-flex shrink-0 items-center justify-center rounded-[10px] bg-ink text-on-ink", className)}>
      <svg width="14" height="14" viewBox="0 0 16 16" fill="none">
        <rect x="2" y="9" width="3" height="5" rx="1" fill="currentColor" />
        <rect x="6.5" y="5" width="3" height="9" rx="1" fill="currentColor" />
        <rect x="11" y="2" width="3" height="12" rx="1" fill="currentColor" opacity="0.55" />
      </svg>
    </span>
  );
}
