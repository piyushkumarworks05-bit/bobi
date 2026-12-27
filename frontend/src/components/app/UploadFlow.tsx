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
const MAX_BYTES = 2_000_000;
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
  if (f.size > MAX_BYTES) return "This file is over 2 MB. Please upload a smaller file.";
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
  const [monitor,setMonitor]=useState(false);
  const [sourceMode,setSourceMode]=useState("file");
  const [url,setUrl]=useState("");
  const [source,setSource]=useState("");
  const [catalog,setCatalog]=useState<string[]>([]);
  useEffect(()=>{ if(sourceMode==="database") api.sources().then(d=>setCatalog(d.sources)).catch(()=>setFormError("Could not load database sources.")); },[sourceMode]);
  const [draftId, setDraftId] = useState(projectId);
  const [header, setHeader] = useState("");
  const [sheet, setSheet] = useState("");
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
    if (sourceMode==="file" && !file) {
      setFileError(fileError ?? "Choose a file to analyse.");
      bad = true;
    }
    if (bad || (sourceMode==="file" && !file)) return;
    if ((sourceMode==="url"&&!url.trim()) || (sourceMode==="database"&&!source)) {
      setFormError("Choose a source before importing.");return;
    }
    if (sourceMode==="file" && file && /[.](csv|tsv|xlsx)$/i.test(file.name) && !header) {
      setFormError("Choose whether the first row contains column names.");
      return;
    }
    if (!draftId && !goal.trim()) {
      setFormError("Describe the business decision you want to make.");
      return;
    }

    try {
      const id =
        draftId ??
        (await api.createProject({ name: name.trim(), business_type: businessType, goal: goal.trim() })).project_id;
      setStatus(null);
      setDraftId(id);
      setPhase({ kind: "working", id });
      const res = sourceMode!=="file" ? await api.importSource(id,sourceMode==="url"?{url,header,sheet,monitor}:{source,monitor}) : await api.uploadFile(id, file!, "?" + new URLSearchParams({
        header: /[.](csv|tsv|xlsx)$/i.test(file!.name) ? header : "",
        sheet: /[.]xlsx$/i.test(file!.name) ? sheet : "",
      }));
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
        <label className="text-ui">Data source
          <select value={sourceMode} onChange={e=>{setSourceMode(e.target.value);setFormError(null);setFileError(null);}} className="mt-1 block w-full rounded-input border border-line bg-surface p-3">
            <option value="file">Upload file</option>
            <option value="url">Google Sheets or public HTTPS file</option>
            <option value="database">PostgreSQL</option>
          </select>
        </label>
        {sourceMode==="url"&&<label className="text-ui">Public link
          <input type="url" value={url} onChange={e=>setUrl(e.target.value)} placeholder="https://" className="my-2 block w-full rounded-input border border-line bg-surface p-3"/>
          Use only public data you have permission to share. Do not include access keys.
        </label>}
        {sourceMode==="database"&&<label className="text-ui">Approved table or view
          <select value={source} className="mt-1 block w-full rounded-input border border-line bg-surface p-3" onChange={e=>setSource(e.target.value)}>
            <option value="">{catalog.length?"Choose a source":"No sources assigned to this account"}</option>
            {catalog.map(x=><option key={x}>{x}</option>)}
          </select>
        </label>}
        {sourceMode!=="file"&&<label className="text-ui"><input type="checkbox" checked={monitor} onChange={e=>setMonitor(e.target.checked)}/> Remember the source in my encrypted workspace and check daily while signed in with BOBI open. Changes create separate projects for review.</label>}
        {sourceMode==="file"&&<label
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
            CSV, TSV, Excel or JSON · up to 2 MB
          </span>
        </label>}
        {fileError && (
          <p id={`${dropId}-err`} role="alert" className="flex items-center gap-2 text-ui text-down">
            <X aria-hidden size={14} strokeWidth={2} /> {fileError}
          </p>
        )}
      </div>

      <div className="surface flex flex-col gap-6 rounded-card p-6">
        {!draftId && (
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

            <Field label="What do you want to find out?" htmlFor={`${uid}-goal`} hint="Describe the decision this analysis should support.">
              <textarea
                id={`${uid}-goal`}
                required maxLength={2000} value={goal}
                onChange={(e) => setGoal(e.target.value)}
                rows={3}
                placeholder="e.g. Why did revenue jump in August?"
                className="w-full resize-none rounded-input bg-surface px-4 py-3 text-body text-fg placeholder:text-fg-3 shadow-[inset_0_0_0_1px_var(--line)] transition-[box-shadow] duration-[160ms] hover:shadow-[inset_0_0_0_1px_var(--text-3)] focus-visible:shadow-[inset_0_0_0_2px_var(--focus)] focus-visible:outline-none"
              />
            </Field>
          </>
        )}

        {draftId && (
          <div>
            <h2 className="text-h4 font-semibold">Add your data</h2>
            <p className="mt-2 text-ui text-fg-2">This project has no file yet. Upload one to start the checks.</p>
          </div>
        )}

        {(sourceMode==="url" || (sourceMode==="file" && file && /[.](csv|tsv|xlsx)$/i.test(file.name))) && (
          <div className="grid gap-3 text-ui">
            <label>First row
              <select required className="mt-1 block w-full rounded-input border border-line bg-surface p-3" value={header} onChange={e => setHeader(e.target.value)}>
                <option value="">Select the first row type</option>
                <option value="yes">Column names</option>
                <option value="no">Data values</option>
              </select>
            </label>
            {(sourceMode==="url" || (file && /[.]xlsx$/i.test(file.name))) && <label>Sheet name for a multi-sheet workbook
              <input className="mt-1 block w-full rounded-input border border-line bg-surface p-3" value={sheet} onChange={e => setSheet(e.target.value)} />
            </label>}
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
            You can undo automatic formatting fixes before confirming. Your original is always kept.
          </p>
        </div>
      </div>
    </form>
  );
}
