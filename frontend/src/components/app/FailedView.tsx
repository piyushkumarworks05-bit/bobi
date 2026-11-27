"use client";

import Link from "next/link";
import { FileX2 } from "lucide-react";

/** Upload or analysis failed: the engine's error text, as-is, and two ways out. */
export function FailedView({ error, retryHref = "/app/new" }: { error: string | null; retryHref?: string }) {
  return (
    <section className="surface rise mx-auto flex max-w-xl flex-col items-start gap-6 rounded-card p-8" aria-labelledby="failed-title">
      <span className="inline-flex size-12 items-center justify-center rounded-full bg-[color-mix(in_srgb,var(--down)_14%,transparent)] text-down">
        <FileX2 aria-hidden size={22} strokeWidth={1.75} />
      </span>
      <div>
        <h2 id="failed-title" className="text-h3 font-semibold">
          I couldn&rsquo;t finish this one
        </h2>
        <p role="alert" className="mt-3 text-body text-fg">
          {error ?? "Something went wrong. Please try again."}
        </p>
        <p className="mt-2 text-ui text-fg-2">Your original file is untouched.</p>
      </div>
      <div className="flex flex-wrap gap-3">
        <Link
          href={retryHref}
          className="inline-flex h-11 items-center rounded-full bg-ink px-5 text-ui font-medium text-on-ink transition-[opacity,transform] duration-[160ms] hover:opacity-90 active:scale-[0.97]"
        >
          Try another file
        </Link>
        <Link
          href="/app"
          className="glass inline-flex h-11 items-center rounded-full px-5 text-ui font-medium text-fg transition-transform duration-[160ms] active:scale-[0.97]"
        >
          Back to projects
        </Link>
      </div>
    </section>
  );
}
