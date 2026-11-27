"use client";

import { useEffect, useId, useRef, useState, type DragEvent, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { FileSpreadsheet, UploadCloud, X } from "lucide-react";
import { api, ApiError, type Status } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Form";
import { PillButton } from "@/components/ui/Pill";
import { ProgressView } from "./ProgressView";
import { FailedView } from "./FailedView";

const ACCEPT = [".csv", ".tsv", ".xlsx", ".json", ".jsonl"];
const MAX_BYTES = 25 * 1024 * 1024;
const BUSINESS_TYPES = [
  { value: "ecommerce", label: "Ecommerce" },
  { value: "retail", label: "Retail" },
  { value: "saas", label: "SaaS" },
  { value: "services", label: "Services" },
  { value: "other", label: "Something else" },
];

function checkFile(f: File): string | null {
  const name = f.name.toLowerCase();
  if (!ACCEPT.some((ext) => name.endsWith(ext))) {
    return "I can read .csv, .tsv, .xlsx, .json and .jsonl files. Please choose one of those.";
  }
  if (f.size > MAX_BYTES) return "This file is over 25 MB. Please upload a smaller file.";
  if (f.size === 0) return "This file is empty. Please choose another one.";
  return null;
}

function sizeLabel(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

type Phase = { kind: "form" } | { kind: "working"; id: string } | { kind: "failed"; error: string | null };

/**
 * New analysis (name, business type, goal + file) or, with `projectId`, upload into an empty project.
 * While the upload request is pending, the status is polled in parallel and shown as Progress.
 */
export function UploadFlow({ projectId }: { projectId?: string }) {
  const router = useRouter();
  const uid = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);
  const [businessType, setBusinessType] = useState("ecommerce");
  const [goal, setGoal] = useState("");
  const [dragging, setDragging] = useState(false);
  const [phase, setPhase] = useState<Phase>({ kind: "form" });
  const [status, setStatus] = useState<Status | null>(null);

  // Poll status while the upload request is pending.
  const workingId = phase.kind === "working" ? phase.id : null;
  useEffect(() => {
    if (!workingId) return;
    let live = true;
    const tick = () =>
      api
        .getStatus(workingId)
        .then((s) => live && setStatus(s))
        .catch(() => {});
    tick();
    const t = setInterval(tick, 1500);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [workingId]);

  function choose(f: File | undefined | null) {
    if (!f) return;
    const err = checkFile(f);
    setFileError(err);
    setFile(err ? null : f);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    choose(e.dataTransfer.files?.[0]);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    let bad = false;
    if (!projectId && !name.trim()) {
      setNameError("Give this analysis a name.");
      bad = true;
    }
    if (!file) {
      setFileError(fileError ?? "Choose a file to analyse.");
      bad = true;
    }
    if (bad || !file) return;

    try {
      const id =
        projectId ??
        (await api.createProject({ name: name.trim(), business_type: businessType, goal: goal.trim() })).project_id;
      setStatus(null);
      setPhase({ kind: "working", id });
      const res = await api.uploadFile(id, file);
      if (res.status === "failed") {
        setPhase({ kind: "failed", error: res.error ?? null });
        return;
      }
      router.push(`/app/p/${id}`);
    } catch (err) {
      setPhase({ kind: "form" });
      setFormError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    }
  }

  if (phase.kind === "working") return <ProgressView status={status} filename={file?.name} />;
  if (phase.kind === "failed") return <FailedView error={phase.error} />;

  const dropId = `${uid}-file`;

  return (
    <form onSubmit={submit} noValidate className="grid gap-6 lg:grid-cols-[1.15fr_1fr]">
      <div className="flex flex-col gap-3">
        <label
          htmlFor={dropId}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            "glass group relative flex min-h-80 cursor-pointer flex-col items-center justify-center gap-5 rounded-card p-8 text-center",
            "transition-[box-shadow,transform] duration-[200ms] ease-[var(--ease)] focus-within:shadow-[inset_0_0_0_2px_var(--focus)]",
            dragging && "scale-[1.01] shadow-[inset_0_0_0_2px_var(--ink)]",
            fileError && "shadow-[inset_0_0_0_2px_var(--down)]",
          )}
        >
          <input
            ref={inputRef}
            id={dropId}
            type="file"
            accept={ACCEPT.join(",")}
            className="sr-only"
            aria-describedby={`${dropId}-hint ${fileError ? `${dropId}-err` : ""}`}
            onChange={(e) => choose(e.target.files?.[0])}
          />
          {file ? (
            <>
              <span className="inline-flex size-14 items-center justify-center rounded-full bg-ink text-on-ink">
                <FileSpreadsheet aria-hidden size={24} strokeWidth={1.5} />
              </span>
              <span>
                <span className="block text-h4 font-semibold text-fg">{file.name}</span>
                <span className="mt-1 block text-ui text-fg-2">{sizeLabel(file.size)} · Ready to upload</span>
              </span>
              <span className="text-ui font-medium text-fg underline decoration-line underline-offset-4 group-hover:decoration-fg">
                Choose a different file
              </span>
            </>
          ) : (
            <>
              <span className="inline-flex size-14 items-center justify-center rounded-full bg-surface text-fg shadow-[0_0_0_1px_var(--line)] transition-transform duration-[200ms] group-hover:-translate-y-0.5">
                <UploadCloud aria-hidden size={24} strokeWidth={1.5} />
              </span>
              <span>
                <span className="block text-h4 font-semibold text-fg">Drop your file here</span>
                <span className="mt-1 block text-ui text-fg-2">or click to browse</span>
              </span>
            </>
          )}
          <span id={`${dropId}-hint`} className="text-meta text-fg-3">
            CSV, TSV, Excel or JSON · up to 25 MB
          </span>
        </label>
        {fileError && (
          <p id={`${dropId}-err`} role="alert" className="flex items-center gap-2 text-ui text-down">
            <X aria-hidden size={14} strokeWidth={2} /> {fileError}
          </p>
        )}
      </div>

      <div className="surface flex flex-col gap-6 rounded-card p-6">
        {!projectId && (
          <>
            <Field label="Name" htmlFor={`${uid}-name`} hint={nameError ? undefined : "Something you'll recognise later."}>
              <Input
                id={`${uid}-name`}
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  if (nameError) setNameError(null);
                }}
                placeholder="e.g. Online orders, FY26"
                aria-invalid={!!nameError}
                aria-describedby={nameError ? `${uid}-name-err` : undefined}
                className={nameError ? "shadow-[inset_0_0_0_2px_var(--down)]" : undefined}
                autoComplete="off"
              />
              {nameError && (
                <p id={`${uid}-name-err`} className="text-meta text-down">
                  {nameError}
                </p>
              )}
            </Field>

            <fieldset className="flex flex-col gap-2">
              <legend className="mb-2 text-ui font-medium text-fg">Business type</legend>
              <div className="flex flex-wrap gap-2">
                {BUSINESS_TYPES.map((b) => (
                  <PillButton key={b.value} selected={businessType === b.value} onClick={() => setBusinessType(b.value)}>
                    {b.label}
                  </PillButton>
                ))}
              </div>
            </fieldset>

            <Field label="What do you want to find out?" htmlFor={`${uid}-goal`} hint="Optional. It helps me pick what to look at first.">
              <textarea
                id={`${uid}-goal`}
                value={goal}
                onChange={(e) => setGoal(e.target.value)}
                rows={3}
                placeholder="e.g. Why did revenue jump in August?"
                className="w-full resize-none rounded-input bg-surface px-4 py-3 text-body text-fg placeholder:text-fg-3 shadow-[inset_0_0_0_1px_var(--line)] transition-[box-shadow] duration-[160ms] hover:shadow-[inset_0_0_0_1px_var(--text-3)] focus-visible:shadow-[inset_0_0_0_2px_var(--focus)] focus-visible:outline-none"
              />
            </Field>
          </>
        )}

        {projectId && (
          <div>
            <h2 className="text-h4 font-semibold">Add your data</h2>
            <p className="mt-2 text-ui text-fg-2">This project has no file yet. Upload one to start the checks.</p>
          </div>
        )}

        <div className="mt-auto flex flex-col gap-3">
          {formError && (
            <p role="alert" className="text-ui text-down">
              {formError}
            </p>
          )}
          <Button type="submit" size="lg" className="w-full">
            {projectId ? "Upload and check" : "Start analysis"}
          </Button>
          <p className="text-center text-meta text-fg-2">
            I&rsquo;ll check the file and ask before changing anything. Your original is always kept.
          </p>
        </div>
      </div>
    </form>
  );
}
