"use client";

import { useEffect, useState } from "react";
import { Lock, Undo2, Wand2, Eye } from "lucide-react";
import { api, ApiError, type Change } from "@/lib/api";
import { useDelayed, useRequiredProject } from "@/lib/project";
import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Form";
import { ErrorState } from "@/components/app/parts";
import { useToast } from "@/components/app/Toast";

export default function ChangesPage() {
  const { id, status, refresh } = useRequiredProject();
  const toast = useToast();
  const [changes, setChanges] = useState<Change[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const slow = useDelayed(!changes && !error);

  useEffect(() => {
    let live = true;
    api
      .getChanges(id)
      .then((r) => live && setChanges(r.changes))
      .catch((e) => live && setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again."));
    return () => {
      live = false;
    };
  }, [id]);

  // Undo is only possible before you confirm.
  const canUndo = status?.stage === "needs_answers";

  async function undo(c: Change) {
    setBusy(c.id);
    try {
      await api.undoChange(id, c.id);
      const [fresh] = await Promise.all([api.getChanges(id), api.getQuestions(id), refresh()]);
      setChanges(fresh.changes);
      toast.show("Undone. I'll ask you about this instead.");
    } catch (e) {
      toast.show(e instanceof ApiError ? e.message : "Something went wrong. Please try again.", "error");
    } finally {
      setBusy(null);
    }
  }

  if (error) return <ErrorState message={error} action={{ href: `/app/p/${id}`, label: "Go to overview" }} />;
  if (!changes) {
    return slow ? (
      <div className="flex flex-col gap-3" aria-busy="true">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-20 rounded-card" />
        ))}
      </div>
    ) : null;
  }

  const fixes = changes.filter((c) => c.undoable);
  const notes = changes.filter((c) => !c.undoable);

  return (
    <div className="flex max-w-4xl flex-col gap-8">
      <p className="max-w-[62ch] text-body text-fg-2">
        Small, safe clean-ups I made on my own, and checks that needed no change. Anything bigger, I ask you about first.
        {status?.stage === "ready" && " These are locked now that you've confirmed."}
      </p>

      {changes.length === 0 && (
        <p className="surface rounded-card p-6 text-body text-fg-2">I haven&rsquo;t changed anything in this file.</p>
      )}

      {fixes.length > 0 && (
        <section aria-labelledby="fixes-h">
          <h2 id="fixes-h" className="mb-3 text-h4 font-semibold">
            Fixed automatically
          </h2>
          <ul className="surface rounded-card px-6">
            {fixes.map((c, i) => (
              <li key={c.id} className="rise flex items-start gap-4 border-b border-line py-5 last:border-0" style={{ ["--i" as string]: i }}>
                <span className="mt-0.5 inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-ink text-on-ink">
                  <Wand2 aria-hidden size={15} strokeWidth={1.75} />
                </span>
                <p className="min-w-0 flex-1 pt-1 text-ui text-fg">{c.text}</p>
                {canUndo ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => undo(c)}
                    disabled={busy !== null}
                    iconLeft={<Undo2 aria-hidden size={14} strokeWidth={1.75} />}
                  >
                    {busy === c.id ? "Undoing…" : "Undo"}
                  </Button>
                ) : (
                  <span className="mt-1 inline-flex items-center gap-1.5 text-meta text-fg-3">
                    <Lock aria-hidden size={13} strokeWidth={1.75} />
                    Locked
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {notes.length > 0 && (
        <section aria-labelledby="notes-h">
          <h2 id="notes-h" className="mb-3 text-h4 font-semibold">
            Checked, no change needed
          </h2>
          <ul className="surface rounded-card px-6">
            {notes.map((c) => (
              <li key={c.id} className="flex items-start gap-4 border-b border-line py-5 last:border-0">
                <span className="mt-0.5 inline-flex size-8 shrink-0 items-center justify-center rounded-full text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]">
                  <Eye aria-hidden size={15} strokeWidth={1.75} />
                </span>
                <p className="min-w-0 flex-1 pt-1 text-ui text-fg">{c.text}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
