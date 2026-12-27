"use client";
import {ReviewFiles} from "@/components/app/ReviewFiles";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, FileSpreadsheet, Plus } from "lucide-react";
import { api, ApiError, type ProjectSummary } from "@/lib/api";
import { useDelayed } from "@/lib/project";
import type { Stage } from "@/lib/stage";
import { Skeleton } from "@/components/ui/Form";
import { StagePill } from "@/components/ui/Pill";
import { ErrorState } from "@/components/app/parts";

function action(p: ProjectSummary): { label: string; href: string } {
  const base = `/app/p/${p.project_id}`;
  const map: Record<Stage, { label: string; href: string }> = {
    empty: { label: "Upload a file", href: base },
    checking: { label: "See progress", href: base },
    applying: { label: "See progress", href: base },
    analysing: { label: "See progress", href: base },
    needs_answers: {
      label: p.questions_open === 1 ? "Answer 1 question" : `Answer ${p.questions_open} questions`,
      href: `${base}/questions`,
    },
    ready: { label: "Open insights", href: `${base}/insights` },
    failed: { label: "See what went wrong", href: base },
  };
  return map[p.stage];
}

const dateFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

function updated(iso: string) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `Updated ${dateFmt.format(d)}`;
}

function ProjectCard({ p, i }: { p: ProjectSummary; i: number }) {
  const a = action(p);
  return (
    <li className="rise" style={{ ["--i" as string]: i }}>
      <Link
        href={a.href}
        className="surface group flex h-full flex-col gap-6 rounded-card p-6 transition-[transform,box-shadow] duration-[200ms] ease-[var(--ease)] hover:-translate-y-0.5 hover:shadow-[0_0_0_1px_var(--line),0_18px_40px_-24px_rgba(0,0,0,0.35)] active:scale-[0.99]"
      >
        <div className="flex items-start justify-between gap-3">
          <span className="inline-flex size-11 items-center justify-center rounded-[14px] bg-ink text-on-ink">
            <FileSpreadsheet aria-hidden size={20} strokeWidth={1.5} />
          </span>
          <StagePill stage={p.stage} />
        </div>
        <div className="min-w-0">
          <h2 className="truncate text-h4 font-semibold text-fg">{p.name}</h2>
          <p className="mt-1 truncate font-mono text-meta text-fg-2">{p.filename}</p>
        </div>
        <dl className="grid grid-cols-2 gap-3 text-ui">
          <div>
            <dt className="text-meta text-fg-2">Rows</dt>
            <dd className="font-medium text-fg tabular-nums">{p.rows}</dd>
          </div>
          <div>
            <dt className="text-meta text-fg-2">Questions open</dt>
            <dd className="font-medium text-fg tabular-nums">{p.questions_open}</dd>
          </div>
        </dl>
        <div className="mt-auto flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-line pt-4">
          <span className="whitespace-nowrap text-meta text-fg-2">{updated(p.updated_at)}</span>
          <span className="inline-flex items-center whitespace-nowrap gap-1.5 text-ui font-semibold text-fg">
            {a.label}
            <ArrowRight aria-hidden size={16} strokeWidth={1.75} className="transition-transform duration-[200ms] group-hover:translate-x-0.5" />
          </span>
        </div>
      </Link>
    </li>
  );
}

export default function HomePage() {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const slow = useDelayed(!projects && !error);

  const load = () => {
    setError(null);
    api
      .listProjects()
      .then((r) => setProjects(r.projects))
      .catch((e) => setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again."));
  };
  useEffect(load, []);

  if (error) return <ErrorState message={error} action={{ onClick: load, label: "Try again" }} />;

  if (!projects) {
    return slow ? (
      <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true">
        {[0, 1, 2].map((i) => (
          <li key={i}>
            <Skeleton className="h-64 rounded-card" />
          </li>
        ))}
      </ul>
    ) : null;
  }

  if (projects.length === 0) {
    return (
      <section className="surface rise mx-auto flex max-w-lg flex-col items-center gap-5 rounded-card px-8 py-14 text-center">
        <span className="inline-flex size-14 items-center justify-center rounded-full bg-ink text-on-ink">
          <FileSpreadsheet aria-hidden size={24} strokeWidth={1.5} />
        </span>
        <div>
          <h2 className="text-h3 font-semibold">Upload your first file</h2>
          <p className="mt-2 text-body text-fg-2">
            Upload a spreadsheet. I&rsquo;ll check it, ask about anything unclear, then show you what matters.
          </p>
        </div>
        <Link
          href="/app/new"
          className="inline-flex h-12 items-center gap-2 rounded-full bg-ink px-6 text-body font-medium text-on-ink transition-[opacity,transform] duration-[160ms] hover:opacity-90 active:scale-[0.97]"
        >
          <Plus aria-hidden size={18} strokeWidth={1.75} />
          Upload a file
        </Link>
        <ReviewFiles/>
      </section>
    );
  }

  return (
    <>
    <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {projects.map((p, i) => (
        <ProjectCard key={p.project_id} p={p} i={i} />
      ))}
      <li className="rise" style={{ ["--i" as string]: projects.length }}>
        <Link
          href="/app/new"
          className="flex h-full min-h-64 flex-col items-center justify-center gap-3 rounded-card border-[1.5px] border-dashed border-line p-6 text-ui font-medium text-fg-2 transition-colors duration-[160ms] hover:border-fg-3 hover:text-fg"
        >
          <Plus aria-hidden size={22} strokeWidth={1.5} />
          New analysis
        </Link>
      </li>
    </ul>
    <ReviewFiles/>
    </>
  );
}
