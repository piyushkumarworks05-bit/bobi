import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

type CardProps = HTMLAttributes<HTMLDivElement> & {
  /** glass = frosted panel on the canvas; surface = solid card; ink = black hero card. */
  tone?: "glass" | "surface" | "ink";
  padded?: boolean;
};

export function Card({ tone = "glass", padded = true, className, ...rest }: CardProps) {
  return (
    <div
      className={cn(
        "rounded-card",
        tone === "glass" && "glass",
        tone === "surface" && "surface",
        tone === "ink" && "ink",
        padded && "p-6",
        className,
      )}
      {...rest}
    />
  );
}

export function CardHeader({
  title,
  eyebrow,
  action,
  className,
}: {
  title: React.ReactNode;
  eyebrow?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("mb-4 flex items-start justify-between gap-4", className)}>
      <div className="min-w-0">
        {eyebrow && <p className="mb-1 text-meta font-medium text-fg-2 [.ink_&]:text-on-ink-2">{eyebrow}</p>}
        <h3 className="text-h4 font-semibold">{title}</h3>
      </div>
      {action}
    </div>
  );
}
