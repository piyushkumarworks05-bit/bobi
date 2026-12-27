"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, CornerDownLeft, History, ShieldCheck } from "lucide-react";
import { api, ApiError, type Question, type QuestionList } from "@/lib/api";
import { cn } from "@/lib/cn";
import { isBusy, useDelayed, useRequiredProject } from "@/lib/project";
import { Button } from "@/components/ui/Button";
import { Checkbox, OptionTile, SegmentedProgress, Skeleton } from "@/components/ui/Form";
import { SeverityDot } from "@/components/ui/Pill";
import { DataTable, ErrorState, Kbd } from "@/components/app/parts";
import { useToast } from "@/components/app/Toast";

const NOTE = "Nothing changes until you confirm. Your original file is always kept.";

function QuestionsSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true">
      <Skeleton className="h-10 w-2/3" />
      <Skeleton className="h-1.5 w-full" />
      <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
        <Skeleton className="h-96 rounded-card max-lg:hidden" />
        <Skeleton className="h-[520px] rounded-card" />
      </div>
    </div>
  );
}

function answerText(q: Question) {
  if (!q.answer) return null;
  if (q.answer.skipped || !q.answer.option_id) return "Skipped";
  return q.options.find((o) => o.id === q.answer!.option_id)?.label ?? "Answered";
}

/** The next unanswered question after `from` (wrapping round), or the review when none are left. */
function nextOpen(questions: Question[], from: number): number | "summary" {
  for (let step = 1; step <= questions.length; step++) {
    const i = (from + step) % questions.length;
    if (!questions[i].answer) return i;
  }
  return "summary";
}

/* --------------------------------------------------------------- list */

function QuestionNav({
  questions,
  current,
  onPick,
}: {
  questions: Question[];
  current: number;
  onPick: (i: number) => void;
}) {
  return (
    <nav aria-label="Questions" className="surface self-start rounded-card p-2 max-lg:hidden">
      <ol className="flex flex-col gap-1">
        {questions.map((q, i) => {
          const done = !!q.answer;
          const active = i === current;
          return (
            <li key={q.id}>
              <button
                type="button"
                onClick={() => onPick(i)}
                aria-current={active ? "step" : undefined}
                className={cn(
                  "flex w-full items-start gap-3 rounded-[16px] px-3 py-3 text-left transition-colors duration-[160ms]",
                  active ? "bg-[color-mix(in_srgb,var(--text)_7%,transparent)]" : "hover:bg-[color-mix(in_srgb,var(--text)_4%,transparent)]",
                )}
              >
                <span className="mt-1.5 shrink-0">
                  <SeverityDot severity={q.severity} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className={cn("line-clamp-2 text-ui", active ? "font-semibold text-fg" : "text-fg")}>{q.title}</span>
                  {q.answer?.skipped && <span className="mt-0.5 block text-meta text-fg-2">Skipped</span>}
                </span>
                <span
                  aria-hidden
                  className={cn(
                    "mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-full transition-[background-color,opacity] duration-[200ms]",
                    done ? "bg-ink text-on-ink" : "shadow-[inset_0_0_0_1.5px_var(--line)]",
                  )}
                >
                  {done && <Check size={12} strokeWidth={3} />}
                </span>
                <span className="sr-only">{done ? (q.answer?.skipped ? "Skipped" : "Answered") : "Not answered"}</span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

/* --------------------------------------------------------------- card */

function QuestionCard({
  q,
  index,
  total,
  selected,
  onSelect,
  applySimilar,
  onApplySimilar,
  saving,
  lastOpen,
  error,
  onBack,
  onSkip,
  onSave,
}: {
  q: Question;
  index: number;
  total: number;
  selected: string | null;
  onSelect: (id: string) => void;
  applySimilar: boolean;
  onApplySimilar: (v: boolean) => void;
  saving: boolean;
  /** Saving this one leaves nothing unanswered, so the next stop is the review. */
  lastOpen: boolean;
  error: string | null;
  onBack: () => void;
  onSkip: () => void;
  onSave: () => void;
}) {
  const flagged = useMemo(() => {
    if (!q.preview) return undefined;
    const keys = new Set(q.preview.highlight.map((h) => `${h.row_id}|${h.column}`));
    const rows = q.preview.rows;
    return (r: number, column: string) => keys.has(`${rows[r]?.row_id}|${column}`);
  }, [q.preview]);

  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    headingRef.current?.focus({ preventScroll: true });
  }, [q.id]);

  return (
    <article key={q.id} className="surface rise flex min-w-0 flex-col gap-6 rounded-card p-6 sm:p-8" aria-labelledby={`q-${q.id}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <span className="text-meta font-medium text-fg-2 tabular-nums">
          Question {index + 1} of {total}
        </span>
        <SeverityDot severity={q.severity} withLabel />
      </div>

      <div>
        <h2 id={`q-${q.id}`} ref={headingRef} tabIndex={-1} className="text-h3 font-semibold text-fg outline-none">
          {q.title}
        </h2>
        <p className="mt-3 max-w-[68ch] text-body text-fg">{q.question}</p>
        <p className="mt-3 max-w-[68ch] text-ui text-fg-2">
          <span className="font-semibold text-fg">Why it matters:</span> {q.why}
        </p>
      </div>

      {q.preview && (
        <div className="flex flex-col gap-2">
          <DataTable
            columns={q.preview.columns}
            rows={q.preview.rows.map((r) => r.cells)}
            flagged={flagged}
            caption={`Rows for: ${q.title}`}
            className="max-h-72"
          />
          {q.preview.more_rows > 0 && <p className="text-meta text-fg-2">+{q.preview.more_rows} more rows</p>}
        </div>
      )}

      <div role="radiogroup" aria-labelledby={`q-${q.id}`} className="flex flex-col gap-2.5">
        {q.options.map((o, i) => (
          <OptionTile
            key={o.id}
            index={i < 9 ? i + 1 : undefined}
            label={o.label}
            effect={o.effect}
            recommended={o.id === q.recommended_option}
            selected={selected === o.id}
            onSelect={() => onSelect(o.id)}
          />
        ))}
      </div>

      {q.similar_count > 0 && (
        <Checkbox
          id={`similar-${q.id}`}
          checked={applySimilar}
          onChange={onApplySimilar}
          label={`Apply to ${q.similar_count} similar`}
        />
      )}

      {error && (
        <p role="alert" className="text-ui text-down">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-3 border-t border-line pt-6">
        <Button variant="ghost" onClick={onBack} disabled={index === 0 || saving} iconLeft={<ArrowLeft size={16} strokeWidth={1.75} />}>
          Back
        </Button>
        <div className="ml-auto flex flex-wrap items-center gap-3">
          {q.required ? <span className="self-center text-meta text-fg-2">Answer required</span> : <Button variant="secondary" onClick={onSkip} disabled={saving}>
            Skip
          </Button>}
          <Button onClick={onSave} disabled={!selected || saving} iconRight={<CornerDownLeft size={15} strokeWidth={1.75} aria-hidden />}>
            {saving ? "Saving…" : lastOpen ? "Save and review" : "Save and next"}
          </Button>
        </div>
      </div>
      <p className="flex items-center gap-2 text-meta text-fg-2">
        <ShieldCheck aria-hidden size={14} strokeWidth={1.75} className="shrink-0" />
        {NOTE}
        <span className="ml-auto hidden items-center gap-1 sm:inline-flex">
          <Kbd>1</Kbd>–<Kbd>{Math.min(4, q.options.length)}</Kbd> to pick · <Kbd>Enter</Kbd> to save
        </span>
      </p>
    </article>
  );
}

/* ------------------------------------------------------------ summary */

function Summary({
  questions,
  onEdit,
  onConfirm,
  confirming,
}: {
  questions: Question[];
  onEdit: (i: number) => void;
  onConfirm: () => void;
  confirming: boolean;
}) {
  const open = questions.filter((q) => !q.answer || (q.required && q.answer.skipped)).length;
  const skipped = questions.filter((q) => q.answer?.skipped).length;
  return (
    <section className="surface rise flex flex-col gap-6 rounded-card p-6 sm:p-8" aria-labelledby="summary-title">
      <div>
        <h2 id="summary-title" className="text-h3 font-semibold">
          Check your answers
        </h2>
        <p className="mt-2 text-body text-fg-2">
          {open > 0
            ? `${open} still need an answer. Review required choices before confirming.`
            : skipped > 0
              ? `You skipped ${skipped}. I'll leave those values as they are.`
              : "Everything is answered. Confirm and I'll start the analysis."}
        </p>
      </div>
      <ol className="flex flex-col">
        {questions.map((q, i) => {
          const a = answerText(q);
          return (
            <li key={q.id} className="flex items-start gap-4 border-b border-line py-4 first:pt-0 last:border-0">
              <span className="mt-1.5 shrink-0">
                <SeverityDot severity={q.severity} />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-ui font-semibold text-fg">{q.title}</p>
                <p className={cn("mt-1 text-ui", a ? "text-fg-2" : "text-down")}>
                  {a ?? "Not answered yet"}
                  {q.answer?.via_similar && " · applied to similar"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => onEdit(i)}
                className="shrink-0 rounded-full px-3 py-1.5 text-ui font-medium text-fg underline decoration-line underline-offset-4 hover:decoration-fg"
              >
                Change<span className="sr-only"> answer for {q.title}</span>
              </button>
            </li>
          );
        })}
      </ol>
      <div className="flex flex-col gap-3 border-t border-line pt-6 sm:flex-row sm:items-center">
        <p className="flex items-center gap-2 text-meta text-fg-2 sm:mr-auto">
          <ShieldCheck aria-hidden size={14} strokeWidth={1.75} className="shrink-0" />
          {NOTE}
        </p>
        <Button size="lg" onClick={onConfirm} disabled={open > 0 || confirming} iconRight={<ArrowRight size={18} strokeWidth={1.75} />}>
          {confirming ? "Starting…" : "Confirm and analyse"}
        </Button>
      </div>
    </section>
  );
}

/* --------------------------------------------------------------- page */

export default function QuestionsPage() {
  const { id, status, refresh } = useRequiredProject();
  const router = useRouter();
  const toast = useToast();
  const [data, setData] = useState<QuestionList | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [index, setIndex] = useState<number | "summary">(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [applySimilar, setApplySimilar] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);

  const stage = status?.stage;
  const open = stage === "needs_answers";
  const slow = useDelayed(!status || (open && !data && !loadError));

  useEffect(() => {
    if (!open) return;
    let live = true;
    api
      .getQuestions(id)
      .then((d) => {
        if (!live) return;
        setData(d);
        const first = d.questions.findIndex((q) => !q.answer);
        setIndex(first === -1 ? "summary" : first);
      })
      .catch((e) => live && setLoadError(e instanceof ApiError ? e.message : "Something went wrong. Please try again."));
    return () => {
      live = false;
    };
  }, [id, open]);

  const questions = data?.questions ?? [];
  const current = typeof index === "number" ? questions[index] : undefined;

  // Reset the selection to the saved answer whenever the question changes.
  useEffect(() => {
    setSelected(current?.answer?.option_id ?? null);
    setApplySimilar(current?.answer ? !!current.answer.via_similar : true);
    setSaveError(null);
  }, [current?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const goTo = (i: number | "summary") => {
    setIndex(i);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const submit = useCallback(
    async (optionId: string | null) => {
      if (!current || typeof index !== "number" || saving) return;
      setSaving(true);
      setSaveError(null);
      try {
        const updated = await api.answerQuestion(id, current.id, {
          option_id: optionId,
          apply_to_similar: current.similar_count > 0 && applySimilar,
        });
        // "Apply to similar" can answer other questions too, so re-read the list; fall back to the
        // single updated question if that read fails.
        const merged = questions.map((q) => (q.id === updated.id ? updated : q));
        const fresh = await api.getQuestions(id).catch(() => null);
        const next = fresh ? fresh.questions : merged;
        setData((d) => (fresh ? fresh : d ? { ...d, questions: merged } : d));
        refresh();
        goTo(nextOpen(next, index));
      } catch (e) {
        setSaveError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
      } finally {
        setSaving(false);
      }
    },
    [current, index, saving, id, applySimilar, refresh, questions],
  );

  // Keys 1–4 pick an answer; Enter saves and moves on.
  useEffect(() => {
    if (!current) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [contenteditable='true'], [role='dialog'], [role='menu']")) return;
      const n = Number(e.key);
      if (Number.isInteger(n) && n >= 1 && n <= Math.min(4, current.options.length)) {
        e.preventDefault();
        setSelected(current.options[n - 1].id);
        return;
      }
      if (e.key === "Enter") {
        const onRadio = t.getAttribute("role") === "radio";
        if (t.tagName === "BUTTON" && !onRadio) return; // let the focused button act
        if (!selected) return;
        e.preventDefault();
        submit(selected);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, selected, submit]);

  async function confirm() {
    setConfirming(true);
    const done = api.confirm(id);
    done
      .then(() => refresh())
      .catch((e) => {
        toast.show(e instanceof ApiError ? e.message : "Something went wrong. Please try again.", "error");
        refresh();
      });
    // Show progress while the analysis runs; the overview routes to Insights once ready.
    await new Promise((r) => setTimeout(r, 60));
    await refresh();
    router.push(`/app/p/${id}`);
  }

  /* ---- states */

  if (!status) return slow ? <QuestionsSkeleton /> : null;

  if (!open) {
    const msg =
      stage === "ready"
        ? { text: "Your answers are confirmed and the analysis is ready.", href: `/app/p/${id}/insights`, label: "Open insights" }
        : isBusy(stage)
          ? { text: "I'm still working on your file. Questions appear here once the checks finish.", href: `/app/p/${id}`, label: "See progress" }
          : { text: "There are no questions for this project right now.", href: `/app/p/${id}`, label: "Go to overview" };
    return (
      <div className="surface rise flex max-w-xl flex-col items-start gap-4 rounded-card p-6">
        <p className="text-body text-fg">{msg.text}</p>
        <Link href={msg.href} className="inline-flex h-10 items-center gap-2 rounded-full bg-ink px-4 text-ui font-medium text-on-ink hover:opacity-90">
          {msg.label} <ArrowRight aria-hidden size={16} strokeWidth={1.75} />
        </Link>
      </div>
    );
  }

  if (loadError) return <ErrorState message={loadError} action={{ href: `/app/p/${id}`, label: "Go to overview" }} />;
  if (!data) return slow ? <QuestionsSkeleton /> : null;

  const done = questions.map((q) => !!q.answer);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h2 className="max-w-[24ch] text-h2 font-semibold tracking-[-0.025em] text-fg max-md:text-h3">
            Before I analyse, I need you to confirm {data.total} things
          </h2>
          <Link
            href={`/app/p/${id}/changes`}
            className="inline-flex items-center gap-2 text-ui font-medium text-fg-2 hover:text-fg"
          >
            <History aria-hidden size={16} strokeWidth={1.6} />
            See what I already fixed
          </Link>
        </div>
        <SegmentedProgress total={questions.length} done={done} current={typeof index === "number" ? index : undefined} />
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[300px_1fr]">
        <QuestionNav questions={questions} current={typeof index === "number" ? index : -1} onPick={goTo} />
        {index === "summary" || !current ? (
          <Summary questions={questions} onEdit={goTo} onConfirm={confirm} confirming={confirming} />
        ) : (
          <QuestionCard
            q={current}
            index={index as number}
            total={questions.length}
            selected={selected}
            onSelect={setSelected}
            applySimilar={applySimilar}
            onApplySimilar={setApplySimilar}
            saving={saving}
            lastOpen={questions.every((q) => q.id === current.id || !!q.answer)}
            error={saveError}
            onBack={() => goTo(Math.max(0, (index as number) - 1))}
            onSkip={() => submit(null)}
            onSave={() => selected && submit(selected)}
          />
        )}
      </div>
    </div>
  );
}
