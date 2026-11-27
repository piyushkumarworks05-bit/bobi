"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { api, ApiError, type Evidence } from "@/lib/api";
import { useDelayed } from "@/lib/project";
import { IconButton } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Form";
import { DataTable, ErrorState } from "./parts";

/** Right-hand sheet with the rows behind a finding. Opened from a finding's evidence_url. */
export function EvidenceSheet({
  url,
  title,
  onClose,
  errorAction,
}: {
  url: string | null;
  title: string;
  onClose: () => void;
  errorAction?: { href: string; label: string };
}) {
  const [data, setData] = useState<Evidence | null>(null);
  const [error, setError] = useState<string | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const open = !!url;
  const slow = useDelayed(open && !data && !error);

  useEffect(() => {
    if (!url) return;
    let live = true;
    setData(null);
    setError(null);
    api
      .getEvidence(url)
      .then((d) => live && setData(d))
      .catch((e) => live && setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again."));
    return () => {
      live = false;
    };
  }, [url]);

  useEffect(() => {
    if (!open) return;
    returnFocus.current = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Tab" && panelRef.current) {
        const f = panelRef.current.querySelectorAll<HTMLElement>('button, [href], [tabindex]:not([tabindex="-1"])');
        if (!f.length) return;
        const first = f[0];
        const last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
      returnFocus.current?.focus();
    };
  }, [open, onClose]);

  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <div className="fixed inset-0 z-40">
      <div aria-hidden className="sheet-scrim absolute inset-0 bg-black/30 dark:bg-black/60" onClick={onClose} />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="evidence-title"
        className="sheet surface absolute inset-y-3 right-3 flex w-[min(760px,calc(100vw-24px))] flex-col rounded-card shadow-[0_30px_80px_-20px_rgba(0,0,0,0.45)]"
      >
        <div className="flex items-start justify-between gap-4 border-b border-line p-6">
          <div className="min-w-0">
            <p className="text-meta font-medium text-fg-2">The data behind this</p>
            <h2 id="evidence-title" className="mt-1 text-h4 font-semibold text-fg">
              {title}
            </h2>
          </div>
          <IconButton ref={closeRef} label="Close" variant="ghost" onClick={onClose}>
            <X size={18} strokeWidth={1.75} />
          </IconButton>
        </div>
        <div className="flex min-h-0 flex-1 flex-col gap-4 p-6">
          {error && <ErrorState message={error} action={errorAction} />}
          {!error && !data && slow && (
            <div className="flex flex-col gap-3" aria-busy="true">
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-80 w-full" />
            </div>
          )}
          {data && (
            <>
              <p className="text-ui text-fg-2">{data.note}</p>
              <DataTable columns={data.columns} rows={data.rows} caption={title} className="min-h-0 flex-1" />
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
