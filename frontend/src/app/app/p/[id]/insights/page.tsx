"use client";

import { useCallback, useState } from "react";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { Studio } from "@/components/app/Studio";
import { BusinessReview } from "@/components/app/BusinessReview";
import { api, type Finding } from "@/lib/api";
import { Skeleton } from "@/components/ui/Form";
import { KpiCard } from "@/components/ui/KpiCard";
import { FindingLabel } from "@/components/ui/Pill";
import { EvidenceSheet } from "@/components/app/EvidenceSheet";
import { ErrorState, SectionTitle } from "@/components/app/parts";
import { useReadyData } from "@/components/app/useReadyData";

/** "revenue_column" → "Revenue column" (a key name, not a business value). */
const keyLabel = (k: string) => {
  const s = k.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

function InsightsSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true">
      <Skeleton className="h-48 rounded-card" />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-40 rounded-card" />
        ))}
      </div>
      <Skeleton className="h-72 rounded-card" />
    </div>
  );
}

function FindingRow({ f, onEvidence, i }: { f: Finding; onEvidence: () => void; i: number }) {
  return (
    <li className="rise flex flex-col gap-3 border-b border-line py-5 first:pt-0 last:border-0 last:pb-0 sm:flex-row sm:items-start sm:gap-6" style={{ ["--i" as string]: i }}>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <FindingLabel label={f.label} id={f.id} />
          {f.impact && (
            <span className="inline-flex h-7 items-center rounded-full px-3 text-meta font-semibold text-fg tabular-nums shadow-[inset_0_0_0_1px_var(--line)]">
              Impact {f.impact}
            </span>
          )}
        </div>
        <h3 className="mt-3 text-body font-semibold text-fg">{f.title}</h3>
        <p className="mt-1 text-ui text-fg-2">{f.detail}</p>
      </div>
      <button
        type="button"
        onClick={onEvidence}
        className="group inline-flex shrink-0 items-center gap-1.5 self-start rounded-full py-1 text-ui font-semibold text-fg sm:mt-9"
      >
        See the data
        <ArrowRight aria-hidden size={16} strokeWidth={1.75} className="transition-transform duration-[200ms] group-hover:translate-x-0.5" />
      </button>
    </li>
  );
}

export default function InsightsPage() {
  const { id, data, error, slow, fallback } = useReadyData(api.getInsights);
  const [evidence, setEvidence] = useState<Finding | null>(null);
  const closeEvidence = useCallback(() => setEvidence(null), []);

  if (error) return <ErrorState message={error} action={fallback} />;
  if (!data) return slow ? <InsightsSkeleton /> : null;

  const defs = Object.entries(data.definitions);

  return (
    <div className="flex flex-col gap-8">
      <BusinessReview id={id} data={data} />
      {data.version && <Studio key={id+data.version} id={id} version={data.version} />}
      {data.warnings.length > 0 && (
        <section
          aria-label="Things to know"
          className="rise flex items-start gap-3 rounded-card bg-[color-mix(in_srgb,var(--amber)_14%,var(--surface))] p-5 shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--amber)_40%,transparent)]"
        >
          <AlertTriangle aria-hidden size={18} strokeWidth={1.75} className="mt-0.5 shrink-0 text-amber" />
          <ul className="flex flex-col gap-1 text-ui text-fg">
            {data.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </section>
      )}

      <section className="ink rise flex flex-col gap-6 rounded-card p-8" aria-labelledby="summary-h">
        <p id="summary-h" className="text-ui font-medium text-on-ink-2">
          Executive summary
        </p>
        <p className="max-w-[60ch] text-[clamp(20px,2vw,26px)] leading-[1.4] font-medium tracking-[-0.01em] text-on-ink">
          {data.summary}
        </p>
        {defs.length > 0 && (
          <ul className="flex flex-wrap gap-2" aria-label="How I read your data">
            {defs.map(([k, v]) => (
              <li
                key={k}
                className="inline-flex h-8 items-center gap-2 rounded-full px-3 text-meta shadow-[inset_0_0_0_1px_var(--ink-line)]"
              >
                <span className="text-on-ink-2">{keyLabel(k)}</span>
                <span className="font-mono font-medium text-on-ink">{v}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="kpi-h">
        <SectionTitle id="kpi-h">Key numbers</SectionTitle>
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {data.kpis.map((k, i) => (
            <li key={k.label} className="rise" style={{ ["--i" as string]: i }}>
              <KpiCard kpi={k} tone="surface" className="h-full" />
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="findings-h" className="surface rounded-card p-6 sm:p-8">
        <SectionTitle id="findings-h">What I found</SectionTitle>
        <ul>
          {data.findings.map((f, i) => (
            <FindingRow key={f.id} f={f} i={i} onEvidence={() => setEvidence(f)} />
          ))}
        </ul>
      </section>

      {!!data.recommendations?.length && <section className="space-y-3">
        <h2 className="text-h4 font-semibold">Suggested next steps</h2>
        <ul className="list-disc space-y-2 pl-5 text-body">{data.recommendations.map((step,i) => <li key={i}>{step}</li>)}</ul>
      </section>}
      <EvidenceSheet
        url={evidence?.evidence_url ?? null}
        title={evidence?.title ?? ""}
        onClose={closeEvidence}
        errorAction={fallback}
      />
    </div>
  );
}
