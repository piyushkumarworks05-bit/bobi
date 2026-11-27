import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export function Section({
  id,
  labelledBy,
  className,
  children,
}: {
  id?: string;
  labelledBy: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={labelledBy} className={cn("scroll-mt-24 px-5 py-24 sm:px-8 lg:py-32", className)}>
      <div className="mx-auto max-w-[1200px]">{children}</div>
    </section>
  );
}

export function SectionHead({
  id,
  eyebrow,
  title,
  lede,
  align = "left",
  className,
}: {
  id: string;
  eyebrow: string;
  title: ReactNode;
  lede?: ReactNode;
  align?: "left" | "center";
  className?: string;
}) {
  return (
    <div className={cn("reveal max-w-[760px]", align === "center" && "mx-auto text-center", className)}>
      <p className="text-meta font-semibold uppercase tracking-[0.12em] text-fg-2">{eyebrow}</p>
      <h2 id={id} className="mt-4 text-[34px] font-semibold leading-[1.08] tracking-[-0.03em] text-fg sm:text-h2 lg:text-[48px]">
        {title}
      </h2>
      {lede && <p className={cn("mt-5 max-w-[60ch] text-[18px] leading-[1.55] text-fg-2", align === "center" && "mx-auto")}>{lede}</p>}
    </div>
  );
}
