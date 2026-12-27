"use client";

import { DashboardExplorer } from "@/components/app/DashboardExplorer";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Skeleton } from "@/components/ui/Form";
import { ChartView, ErrorState } from "@/components/app/parts";
import { useReadyData } from "@/components/app/useReadyData";

function DashboardSkeleton() {
  return (
    <div className="grid gap-4 lg:grid-cols-2" aria-busy="true">
      <Skeleton className="h-[380px] rounded-card lg:col-span-2" />
      {[0, 1, 2, 3].map((i) => (
        <Skeleton key={i} className="h-80 rounded-card" />
      ))}
    </div>
  );
}

export default function DashboardPage() {
  const { id, data, error, slow, fallback } = useReadyData(api.getDashboard);

  if (error) return <ErrorState message={error} action={fallback} />;
  if (!data) return slow ? <DashboardSkeleton /> : null;
  const explorer = data.version && <DashboardExplorer key={id+data.version} id={id} data={data}/>;
  if (data.charts.length === 0) {
    return explorer || <p className="surface rounded-card p-6 text-body text-fg-2">There are no charts for this data yet.</p>;
  }

  const [hero, ...rest] = data.charts;

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {explorer}
      <section aria-labelledby={`c-${hero.id}`} className="ink rise flex min-w-0 flex-col gap-5 rounded-card p-6 sm:p-8 lg:col-span-2">
        <h2 id={`c-${hero.id}`} className="text-h4 font-semibold text-on-ink">
          {hero.title}
        </h2>
        <ChartView chart={hero} onInk height={300} />
      </section>
      {rest.map((c, i) => (
        <section
          key={c.id}
          aria-labelledby={`c-${c.id}`}
          className={cn("surface rise flex min-w-0 flex-col gap-5 rounded-card p-6")}
          style={{ ["--i" as string]: i + 1 }}
        >
          <h2 id={`c-${c.id}`} className="text-h4 font-semibold text-fg">
            {c.title}
          </h2>
          <ChartView chart={c} />
        </section>
      ))}
    </div>
  );
}
