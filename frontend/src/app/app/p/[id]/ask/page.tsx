"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowRight, ArrowUp, Sparkles } from "lucide-react";
import { api, ApiError, type ChatReply } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useRequiredProject } from "@/lib/project";
import { IconButton } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Form";
import { FindingLabel } from "@/components/ui/Pill";
import { EvidenceSheet } from "@/components/app/EvidenceSheet";
import { ChartView, DataTable } from "@/components/app/parts";

const SUGGESTIONS = [
  "What drove the jump in August?",
  "Which channel brings in the most revenue?",
  "How many customers ordered more than once?",
  "Show revenue by city",
];

type Msg = { id: number; role: "you" } & { text: string } | { id: number; role: "bobi"; reply: ChatReply } | { id: number; role: "error"; text: string };

function Reply({ reply, onEvidence }: { reply: ChatReply; onEvidence: (url: string) => void }) {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {reply.label && (
        <div>
          <FindingLabel label={reply.label} />
        </div>
      )}
      <p className="max-w-[68ch] text-body text-fg">{reply.text}</p>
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
          See the data
          <ArrowRight aria-hidden size={16} strokeWidth={1.75} className="transition-transform duration-[200ms] group-hover:translate-x-0.5" />
        </button>
      )}
    </div>
  );
}

export default function AskPage() {
  const { id } = useRequiredProject();
  const [messages, setMessages] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [pending, setPending] = useState(false);
  const [evidence, setEvidence] = useState<string | null>(null);
  const next = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const closeEvidence = useCallback(() => setEvidence(null), []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, pending]);

  async function send(message: string) {
    const m = message.trim();
    if (!m || pending) return;
    setText("");
    setMessages((list) => [...list, { id: next.current++, role: "you", text: m }]);
    setPending(true);
    try {
      const reply = await api.chat(id, m);
      setMessages((list) => [...list, { id: next.current++, role: "bobi", reply }]);
    } catch (e) {
      setMessages((list) => [
        ...list,
        { id: next.current++, role: "error", text: e instanceof ApiError ? e.message : "Something went wrong. Please try again." },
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

  return (
    <div className="mx-auto flex min-h-[60vh] max-w-3xl flex-col gap-6">
      {messages.length === 0 ? (
        <section className="rise flex flex-1 flex-col items-start justify-end gap-6 pt-6">
          <span className="inline-flex size-12 items-center justify-center rounded-full bg-ink text-on-ink">
            <Sparkles aria-hidden size={20} strokeWidth={1.5} />
          </span>
          <div>
            <h2 className="text-h3 font-semibold">Ask a question about your data</h2>
            <p className="mt-2 text-body text-fg-2">Plain words are fine. I&rsquo;ll answer from your verified data and show you the rows behind it.</p>
          </div>
          <ul className="flex flex-wrap gap-2" aria-label="Suggested questions">
            {SUGGESTIONS.map((s) => (
              <li key={s}>
                <button
                  type="button"
                  onClick={() => send(s)}
                  className="glass inline-flex h-10 items-center rounded-full px-4 text-ui font-medium text-fg transition-[transform,background-color] duration-[160ms] hover:bg-surface active:scale-[0.97]"
                >
                  {s}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : (
        <ol className="flex flex-1 flex-col gap-6" aria-live="polite">
          {messages.map((m) => (
            <li key={m.id} className={cn("rise flex", m.role === "you" ? "justify-end" : "justify-start")}>
              {m.role === "you" && (
                <p className="max-w-[80%] rounded-[22px] rounded-br-[8px] bg-ink px-5 py-3 text-body text-on-ink">{m.text}</p>
              )}
              {m.role === "bobi" && (
                <div className="surface w-full max-w-full rounded-[22px] rounded-bl-[8px] p-5">
                  <Reply reply={m.reply} onEvidence={setEvidence} />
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
            <li className="flex" aria-label="Thinking">
              <div className="surface flex w-2/3 flex-col gap-2 rounded-[22px] rounded-bl-[8px] p-5">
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
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(text);
            }
          }}
          placeholder="Ask about revenue, customers, channels…"
          className="max-h-40 min-h-11 flex-1 resize-none bg-transparent py-2.5 text-body text-fg placeholder:text-fg-3 focus-visible:outline-none"
        />
        <IconButton label="Send" variant="ink" type="submit" disabled={!text.trim() || pending} className="size-11">
          <ArrowUp size={18} strokeWidth={2} />
        </IconButton>
      </form>

      <EvidenceSheet url={evidence} title="The rows behind this answer" onClose={closeEvidence} />
    </div>
  );
}
