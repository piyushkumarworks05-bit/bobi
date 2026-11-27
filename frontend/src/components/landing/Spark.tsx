import { useId } from "react";
import { cn } from "@/lib/cn";

/**
 * Light SVG sparkline for the landing page (no chart library on `/`).
 * The raw trend array is used only to plot the line, never shown as a number.
 */
export function Spark({
  values,
  label,
  className,
  color = "var(--indigo)",
  width = 220,
  height = 48,
}: {
  values: number[];
  label: string;
  className?: string;
  color?: string;
  width?: number;
  height?: number;
}) {
  const gid = useId().replace(/[^a-zA-Z0-9]/g, "");
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pad = 3;
  const pts = values.map((v, i) => [
    (i / (values.length - 1)) * width,
    pad + (1 - (v - min) / span) * (height - pad * 2),
  ]);
  const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = `${line} L${width},${height} L0,${height} Z`;
  return (
    <svg
      role="img"
      aria-label={label}
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      className={cn("block h-12 w-full overflow-visible", className)}
    >
      <defs>
        <linearGradient id={`g${gid}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.22" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#g${gid})`} />
      <path d={line} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

/** Bars for small dashboard previews. Heights are plotted from the raw chart array only. */
export function MiniBars({
  values,
  label,
  className,
  colors,
}: {
  values: number[];
  label: string;
  className?: string;
  colors?: string[];
}) {
  const max = Math.max(...values) || 1;
  return (
    <div role="img" aria-label={label} className={cn("flex h-24 items-end gap-1.5", className)}>
      {values.map((v, i) => (
        <span
          key={i}
          className="flex-1 rounded-t-[6px]"
          style={{ height: `${Math.max(6, (v / max) * 100)}%`, background: colors?.[i % colors.length] ?? "var(--indigo)" }}
        />
      ))}
    </div>
  );
}
