"use client";

import Link from "next/link";
import { ArrowRight, BarChart3, Lightbulb, Sparkles } from "lucide-react";
import { useRequiredProject } from "@/lib/project";

/*
 * Chat with your data is not live yet: the engine answers every question with the same
 * "coming soon" line. Rather than offer a chat box that cannot answer, this page says so
 * plainly and points to the parts of BOBI that already work.
 */

const link =
  "group inline-flex h-11 items-center justify-center gap-2 whitespace-nowrap rounded-full px-5 text-ui font-medium " +
  "transition-[transform,background-color,opacity] duration-[160ms] ease-[var(--ease)] active:scale-[0.97]";

export default function AskPage() {
  const { id } = useRequiredProject();
  const p = `/app/p/${id}`;

  return (
    <section className="rise mx-auto flex min-h-[50vh] max-w-2xl flex-col items-start justify-center gap-6 py-6">
      <span className="inline-flex size-12 items-center justify-center rounded-full bg-ink text-on-ink">
        <Sparkles aria-hidden size={20} strokeWidth={1.5} />
      </span>
      <div>
        <p className="text-meta font-semibold uppercase tracking-[0.08em] text-fg-3">Coming soon</p>
        <h2 className="mt-2 text-h3 font-semibold">Asking questions in plain words is on its way</h2>
        <p className="mt-3 max-w-[60ch] text-body text-fg-2">
          Soon you&rsquo;ll be able to type a question like &ldquo;Which channel brings in the most revenue?&rdquo; and get an
          answer with the rows behind it. Until then, Insights and Dashboard already show what matters, and every number
          there is computed from your verified data.
        </p>
      </div>
      <div className="flex flex-wrap gap-3">
        <Link
          href={`${p}/insights`}
          className={`${link} bg-ink text-on-ink shadow-[0_8px_24px_-12px_rgba(0,0,0,0.45)] hover:opacity-90`}
        >
          <Lightbulb aria-hidden size={16} strokeWidth={1.75} />
          See insights
          <ArrowRight
            aria-hidden
            size={16}
            strokeWidth={1.75}
            className="transition-transform duration-[200ms] group-hover:translate-x-0.5"
          />
        </Link>
        <Link href={`${p}/dashboard`} className={`${link} glass text-fg hover:bg-surface`}>
          <BarChart3 aria-hidden size={16} strokeWidth={1.75} />
          Open dashboard
        </Link>
      </div>
    </section>
  );
}
