"use client";

import { useEffect, useRef, useState } from "react";
import { ChartView } from "./parts";
import { api, type Draft,type ProjectSummary, type SqlResult, type SqlLibrary } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { DataTable } from "./parts";

export function SqlEditor({ id }: { id: string }) {
  const [prompt,setPrompt]=useState("");
  const [draft,setDraft]=useState<Draft>();
  const [include,setInclude]=useState(false);
  const [filter,setFilter]=useState("");
  const [schema, setSchema] = useState<SqlLibrary & {columns: string[]; count: number}>();
  const [projects,setProjects]=useState<ProjectSummary[]>([]);
  const [lookup,setLookup]=useState("");
  const [other,setOther]=useState<string[]>([]);
  useEffect(()=>{
    let live=true;
    api.listProjects().then(d=>{if(live)setProjects(d.projects.filter(p=>p.stage==="ready"&&p.project_id!==id));}).catch(()=>{});
    return ()=>{live=false;};
  },[id]);
  useEffect(()=>{
    let live=true;
    setOther([]);
    if(lookup)api.sqlSchema(lookup).then(d=>{if(live)setOther(d.columns);}).catch(e=>{if(live)setError(e.message);});
    return ()=>{live=false;};
  },[lookup]);
  const [sql, setSql] = useState("SELECT * FROM data LIMIT 25");
  const [result, setResult] = useState<SqlResult>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    let live = true;
    api.sqlSchema(id).then(s => { if (live) setSchema(s); })
      .catch(e => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [id]);

  async function suggest(){
    setBusy(true);setError("");setDraft(undefined);
    try{setDraft(await api.draft(id,{question:prompt,statement:include?sql:"",lookup}));}
    catch(e){setError(e instanceof Error?e.message:"Could not prepare a draft.");}
    finally{setBusy(false);}
  }

  function update(value: string) {
    setSql(value);
    setResult(undefined);
    if (schema) setError("");
  }

  function insert(name: string) {
    const input = field.current;
    if (!input) return;
    const quoted = '"' + name.replaceAll('"', '""') + '"';
    const start = input.selectionStart;
    update(sql.slice(0, start) + quoted + sql.slice(input.selectionEnd));
    input.focus();
    requestAnimationFrame(() => input.setSelectionRange(start + quoted.length, start + quoted.length));
  }

  const saved = schema?.saved.includes(sql.trim()) || false;
  async function bookmark() {
    if (!schema) return;
    setBusy(true);
    try {
      const data = await api.saveQuery(id,sql.trim(),!saved);
      setSchema({...schema,...data});
    } catch(e) {setError(e instanceof Error ? e.message : "Save failed.");}
    finally {setBusy(false);}
  }

  function download() {
    if (!result) return;
    const csv = [result.columns, ...result.rows].map(row => row.map(value => {
      const safe = /^\s*[=+@-]/.test(value) && !Number.isFinite(Number(value)) ? "'" + value : value;
      return '"' + safe.replaceAll('"','""') + '"';
    }).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF",csv], {type:"text/csv;charset=utf-8"}));
    const a = document.createElement("a");
    a.href=url; a.download="BOBI-query.csv"; a.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }

  async function run() {
    if (!schema || !sql.trim() || busy) return;
    setBusy(true);
    setError("");
    setResult(undefined);
    try {
      const data = await api.runSql(id,sql,lookup);
      setResult(data);
      setSchema({...schema,history:data.history,saved:data.saved});
    } catch (e) {
      setError(e instanceof Error ? e.message : "Query failed. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="surface min-w-0 space-y-4 rounded-card p-5">
      <h2 className="text-h4 font-semibold">Query your data</h2>
      <p className="text-ui text-fg-2">Run a read-only SQLite SELECT on <code>data</code>. All reviewed rows are included, even orders excluded from Insights. Columns are text. Use CAST for numeric comparisons.</p>
      {schema && <>
        <details className="space-y-3">
          <summary className="cursor-pointer font-semibold">Draft or explain SQL with AI</summary>
          <textarea value={prompt} onChange={e=>setPrompt(e.target.value)} maxLength={1000} className="w-full rounded-input border border-line bg-surface p-3" placeholder="Which channels had the highest revenue?" aria-label="SQL request"/>
          <label className="block"><input type="checkbox" checked={include} onChange={e=>setInclude(e.target.checked)}/> Include current SQL for explanation or fixes</label>
          <p>The AI receives your request, selected column names and any SQL you include. Review the draft before running.</p>
          <Button onClick={suggest} disabled={!prompt.trim()||busy}>Prepare draft</Button>
          {draft&&<div className="space-y-2"><p>{draft.explanation}</p>
            <pre className="overflow-auto whitespace-pre-wrap break-all text-meta">{draft.sql}</pre>
            <p className="text-meta">{draft.plan.join(" · ")}</p>
            <Button variant="secondary" disabled={busy} onClick={()=>{update(draft.sql);setDraft(undefined);}}>Use in editor</Button></div>}
        </details>
        <input value={filter} onChange={e=>setFilter(e.target.value)} placeholder="Find a column" aria-label="Filter column suggestions" className="w-full rounded-input border border-line bg-surface p-2"/>
        <p className="text-meta text-fg-2">{schema.count.toLocaleString()} rows · Select a column to insert it</p>
        <div className="flex max-h-32 flex-wrap gap-2 overflow-auto">
          {schema.columns.filter(c=>c.toLowerCase().includes(filter.toLowerCase())).map(name => <button key={name} disabled={busy} onClick={() => insert(name)} className="rounded-input border border-line px-3 py-1 text-ui hover:underline">{name}</button>)}
        </div>
        <div className="flex flex-wrap gap-3">
          {(["saved","history"] as const).map(group=><select className="min-w-0 max-w-full rounded-input border border-line bg-surface p-2" key={group} value="" disabled={busy} aria-label={group} onChange={e=>update(e.target.value)}>
            <option value="" disabled>{group==="saved"?"Saved queries":"Recent queries"} ({schema[group].length})</option>
            {schema[group].map(q=><option key={q} value={q}>{q.slice(0,80)}</option>)}
          </select>)}
          <Button variant="secondary" disabled={busy||!sql.trim()} onClick={bookmark}>{saved?"Unsave":"Save query"}</Button>
        </div>
        {!!projects.length && <label className="block text-ui">Second reviewed table
          <select disabled={busy} className="mt-1 block w-full rounded-input border border-line bg-surface p-2" value={lookup} onChange={e=>{setDraft(undefined);setLookup(e.target.value);setResult(undefined);setError("");}}>
            <option value="">Only this project</option>
            {projects.map(p=><option key={p.project_id} value={p.project_id}>{p.name} · {p.filename}</option>)}
          </select>
        </label>}
        {lookup && <p className="text-ui text-fg-2">Use <code>lookup</code> in your JOIN. Columns: {other.join(", ")}. Choose this table again when reopening a saved query. Repeated keys can multiply rows.</p>}
        <textarea ref={field} aria-label="SQL query" spellCheck={false} disabled={busy} rows={6} maxLength={2000}
          className="w-full rounded-input border border-line bg-surface p-4 font-mono text-ui"
          value={sql} onChange={e => update(e.target.value)}
          onKeyDown={e => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); void run(); } }} />
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={run} disabled={busy || !sql.trim()}>{busy ? "Running..." : "Run SQL"}</Button>
          <Button variant="secondary" disabled={busy} onClick={() => update("SELECT COUNT(*) AS rows FROM data")}>Count rows</Button>
          <span className="text-meta text-fg-2">Ctrl / Cmd + Enter</span>
        </div>
      </>}
      {!error && !schema && <p role="status">Loading columns...</p>}
      {error && <p role="alert" className="text-ui text-down">{error}</p>}
      {result && <>
        <p role="status" className="text-ui">{result.truncated ? "Showing the first 500 rows" : result.rows.length + " rows returned"}</p>
        <Button variant="secondary" onClick={download}>Download displayed rows as CSV</Button>
        {result.columns.length===2 && result.rows.length>1 && result.rows.length<=30 && result.rows.every(row=>row[1].trim() && Number.isFinite(Number(row[1]))) &&
          <ChartView height={240} chart={{id:"sql",title:result.columns[1],type:"bar",x:result.rows.map(r=>r[0]),series:[{name:result.columns[1],values:result.rows.map(r=>Number(r[1]))}]}}/>}
        <DataTable columns={result.columns} rows={result.rows} caption="SQL results" className="max-h-96" />
      </>}
    </section>
  );
}
