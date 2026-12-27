"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowRight, ArrowUp, ShieldCheck, Sparkles } from "lucide-react";
import { api, ApiError, type ChatReply } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Button, IconButton } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Form";
import { FindingLabel } from "@/components/ui/Pill";
import { EvidenceSheet } from "@/components/app/EvidenceSheet";
import { ChartView, DataTable, ErrorState } from "@/components/app/parts";
import { SqlEditor } from "@/components/app/SqlEditor";
import { useReadyData } from "@/components/app/useReadyData";

/*
 * Ask your data. Each question goes through the engine's checked path: the AI reads the question
 * into a plan, the numbers are computed and re-checked locally, and the reply says how the
 * question was read. When a check fails the reply says so and shows no number.
 */

type Msg =
  | { id: number; role: "you"; text: string }
  | { id: number; role: "bobi"; reply: ChatReply }
  | { id: number; role: "error"; text: string };

function Reply({ reply, onEvidence }: { reply: ChatReply; onEvidence: (url: string) => void }) {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {reply.label && (
        <div>
          <FindingLabel label={reply.label} />
        </div>
      )}
      <p className="max-w-[68ch] whitespace-pre-line text-body text-fg">{reply.text}</p>
      {reply.table && <DataTable columns={reply.table.columns} rows={reply.table.rows} className="max-h-80" />}
      {reply.chart && (
        <div className="surface rounded-[18px] p-4">
          <p className="mb-3 text-ui font-semibold">{reply.chart.title}</p>
          <ChartView chart={reply.chart} height={220} />
        </div>
      )}
      {reply.evidence_url && (
        <button
          type="button"
          onClick={() => onEvidence(reply.evidence_url!)}
          className="group inline-flex items-center gap-1.5 self-start text-ui font-semibold text-fg"
        >
          See the rows behind this
          <ArrowRight
            aria-hidden
            size={16}
            strokeWidth={1.75}
            className="transition-transform duration-[200ms] group-hover:translate-x-0.5"
          />
        </button>
      )}
    </div>
  );
}

export default function AskPage() {
  const { id, data, error, fallback } = useReadyData(api.chatSuggestions);
  const [sqlMode, setSqlMode] = useState(false);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [pending, setPending] = useState(false);
  const [evidence, setEvidence] = useState<string | null>(null);
  useEffect(() => {
    if (!new URLSearchParams(window.location.search).has("objective")) return;
    let active = true;
    api.getInsights(id).then(d => {
      if (active && d.objective) setText(current => current || d.objective || "");
    }).catch(() => {});
    return () => { active = false; };
  }, [id]);
  const next = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const closeEvidence = useCallback(() => setEvidence(null), []);

  useEffect(() => {
    if (messages.length) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, pending]);



  async function send(message: string, decision?: {plan: string; approve: boolean}) {
    const m = message.trim();
    if (!m || pending) return;
    setText("");
    setMessages((list) => [...list, { id: next.current++, role: "you", text: m }]);
    setPending(true);
    try {
      const reply = decision
        ? await api.decidePlan(id, decision.plan, decision.approve)
        : await api.chat(id, m);
      setMessages((list) => [...list, { id: next.current++, role: "bobi", reply }]);
    } catch (e) {
      setMessages((list) => [
        ...list,
        {
          id: next.current++,
          role: "error",
          text: e instanceof ApiError ? e.message : "Something went wrong. Please try again.",
        },
      ]);
    } finally {
      setPending(false);
      inputRef.current?.focus();
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    send(text);
  }

  const suggestions = data?.suggestions ?? [];

  return (
    <div className="mx-auto flex min-h-[60vh] max-w-3xl flex-col gap-6">
      <div className="flex gap-2" role="group" aria-label="Query mode">
        <Button variant={sqlMode ? "secondary" : "primary"} aria-pressed={!sqlMode} onClick={() => setSqlMode(false)}>Ask BOBI</Button>
        <Button variant={sqlMode ? "primary" : "secondary"} aria-pressed={sqlMode} onClick={() => setSqlMode(true)}>SQL</Button>
      </div>
      {sqlMode ? <SqlEditor key={id} id={id} /> : error ? <ErrorState message={error} action={fallback} /> : <>
      {messages.length === 0 ? (
        <section className="rise flex flex-1 flex-col items-start justify-end gap-6 pt-6">
          <span className="inline-flex size-12 items-center justify-center rounded-full bg-ink text-on-ink">
            <Sparkles aria-hidden size={20} strokeWidth={1.5} />
          </span>
          <div>
            <h2 className="text-h3 font-semibold">Ask a question about your data</h2>
            <p className="mt-2 max-w-[60ch] text-body text-fg-2">
              Ask for a total or a count, split by any of your columns. I&rsquo;ll answer from your verified data and
              show you the rows behind it.
            </p>
            <p className="mt-3 flex max-w-[60ch] items-start gap-2 text-ui text-fg-2">
              <ShieldCheck aria-hidden size={16} strokeWidth={1.75} className="mt-0.5 shrink-0 text-fg" />
              Every number is computed on our side and checked before you see it. If a check fails, I&rsquo;ll say so
              instead of guessing.
            </p>
          </div>
          {data === null ? (
            <div className="flex flex-wrap gap-2" aria-hidden>
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-10 w-56 rounded-full" />
              ))}
            </div>
          ) : (
            suggestions.length > 0 && (
              <ul className="flex flex-wrap gap-2" aria-label="Suggested questions">
                {suggestions.map((s) => (
                  <li key={s}>
                    <button
                      type="button"
                      onClick={() => send(s)}
                      className="glass inline-flex min-h-10 items-center rounded-full px-4 py-2 text-left text-ui font-medium text-fg transition-[transform,background-color] duration-[160ms] hover:bg-surface active:scale-[0.97]"
                    >
                      {s}
                    </button>
                  </li>
                ))}
              </ul>
            )
          )}
        </section>
      ) : (
        <ol className="flex flex-1 flex-col gap-6" aria-live="polite">
          {messages.map((m) => (
            <li key={m.id} className={cn("rise flex", m.role === "you" ? "justify-end" : "justify-start")}>
              {m.role === "you" && (
                <p className="max-w-[80%] rounded-[22px] rounded-br-[8px] bg-ink px-5 py-3 text-body text-on-ink">
                  {m.text}
                </p>
              )}
              {m.role === "bobi" && (
                <div className="surface w-full max-w-full rounded-[22px] rounded-bl-[8px] p-5">
                  <Reply reply={m.reply} onEvidence={setEvidence} />
                  {m.reply.plan_id && (
                    <div className="mt-4 space-y-3 border-t border-line pt-4">
                      <details className="text-ui text-fg-2">
                        <summary className="cursor-pointer">Review analysis details</summary>
                        <pre className="mt-2 overflow-auto whitespace-pre-wrap break-all text-meta">{JSON.stringify(m.reply.plan, null, 2)}</pre>
                      </details>
                      {messages.at(-1)?.id === m.id && (
                        <div className="flex flex-wrap gap-3">
                          <Button disabled={pending} onClick={() => send("Run this analysis", {plan: m.reply.plan_id!, approve: true})}>Approve and run</Button>
                          <Button disabled={pending} variant="secondary" onClick={() => send("Dismiss plan", {plan: m.reply.plan_id!, approve: false})}>Dismiss</Button>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
              {m.role === "error" && (
                <p role="alert" className="surface max-w-[80%] rounded-[22px] px-5 py-3 text-body text-down">
                  {m.text}
                </p>
              )}
            </li>
          ))}
          {pending && (
            <li className="flex" aria-label="Working on your answer">
              <div className="surface flex w-2/3 flex-col gap-3 rounded-[22px] rounded-bl-[8px] p-5">
                <p className="text-ui text-fg-2">Checking your request…</p>
                <Skeleton className="h-3 w-full" />
                <Skeleton className="h-3 w-4/5" />
              </div>
            </li>
          )}
        </ol>
      )}
      <div ref={endRef} />

      <form
        onSubmit={onSubmit}
        className="surface sticky bottom-6 flex items-end gap-2 rounded-[26px] p-2 pl-5 max-md:bottom-24"
      >
        <label htmlFor="ask-input" className="sr-only">
          Your question
        </label>
        <textarea
          id="ask-input"
          ref={inputRef}
          value={text}
          rows={1}
          maxLength={2000}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(text);
            }
          }}
          placeholder="For example: total revenue by channel"
          className="max-h-40 min-h-11 flex-1 resize-none bg-transparent py-2.5 text-body text-fg placeholder:text-fg-3 focus-visible:outline-none"
        />
        <IconButton label="Send" variant="ink" type="submit" disabled={!text.trim() || pending} className="size-11">
          <ArrowUp size={18} strokeWidth={2} />
        </IconButton>
      </form>

      <EvidenceSheet url={evidence} title="The rows behind this answer" onClose={closeEvidence} />
      </>}
    </div>
  );
}
