"use client";

import Link from "next/link";
import { useState } from "react";
import { api, type Insights } from "@/lib/api";
import { Button } from "@/components/ui/Button";

export function BusinessReview({ id, data }: { id: string; data: Insights }) {
  const [brand,setBrand]=useState("");
  const [accent,setAccent]=useState("#11695e");
  const [download, setDownload] = useState("");
  const [error, setError] = useState("");
  if (!data.version) return null;

  async function save(kind: "pdf" | "pptx" | "xlsx") {
    setDownload(kind);
    setError("");
    try {
      const url = URL.createObjectURL(kind === "xlsx" ? await api.briefingPdf(id,kind) : await api.report(id, kind,brand,accent.slice(1)));
      const a = document.createElement("a");
      a.href = url;
      a.download = "BOBI-review." + kind;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Download failed. Please retry.");
    } finally {
      setDownload("");
    }
  }

  return (
    <section className="surface space-y-3 rounded-card p-5">
      <h2 className="text-ui font-semibold">Business objective</h2>
      <p className="whitespace-pre-wrap">{data.objective || "Business overview"}</p>
      <p className="break-all text-meta text-fg-2">{data.source} / Version {data.version}</p>
      {!!data.skipped?.length && <p className="text-ui">Left unchanged after review: {data.skipped.join(", ")}</p>}
      <details className="text-ui">
        <summary className="cursor-pointer">Brand the PDF and PowerPoint</summary>
        <label>Report heading <input maxLength={32} className="my-2 rounded-input border border-line bg-surface p-2" placeholder="BOBI" value={brand} onChange={e=>setBrand(e.target.value)}/></label>
        <label className="ml-3">Accent <input type="color" value={accent} onChange={e=>setAccent(e.target.value)}/></label>
      </details>
      <div className="flex flex-wrap items-center gap-3">
        {(["pdf", "pptx", "xlsx"] as const).map(kind => (
          <Button key={kind} disabled={!!download} variant="secondary" onClick={() => save(kind)}>
            {download === kind ? "Preparing..." : kind === "pdf" ? "Download PDF" : kind === "xlsx" ? "Download Excel" : "Download PowerPoint"}
          </Button>
        ))}
        <Link className="text-ui underline" href={`/app/p/${id}/ask?objective=1`}>Explore in Ask</Link>
      </div>
      {error && <p role="alert" className="text-ui text-down">{error}</p>}
    </section>
  );
}
