"use client";
import {useState} from "react";
import {api} from "@/lib/api";
import {Button} from "@/components/ui/Button";

const field="block w-full rounded-input border border-line bg-surface p-2";
const options={forecast:"Multivariable forecast",retention:"Customer lifetime value and churn",benchmark:"Custom benchmark",worldbank:"World Bank sector growth",relationships:"Discover workbook relationships",versions:"Restore a data version"};

export function Models({id,version,columns}:{id:string;version:string;columns:{id:string;name:string}[]}){
  const [model,choose]=useState("forecast");
  const [lines,show]=useState<string[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,fail]=useState("");
  async function run(config:Record<string,unknown>){
    setBusy(true);fail("");show([]);
    try{
      const result=await api.studio<{lines:string[]}>(id,"models",{version,confirmed:true,config});

      show(result.lines);
    }catch(e){fail(e instanceof Error?e.message:"Unable to run analysis.");}
    finally{setBusy(false);}
  }
  const column=(label:string,key:string)=><label>{label}<select required className={field} name={key}>
    <option value="">Choose a column</option>{columns.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>;
  return <details className="rounded-input border border-line p-3">
    <summary className="cursor-pointer font-semibold">Forecasts, customers, benchmarks and data recovery</summary>
    <form key={model} onChange={()=>{show([]);fail("");}} onSubmit={e=>{
      e.preventDefault();
      const data=new FormData(e.currentTarget);
      void run({...Object.fromEntries(data),model,drivers:data.getAll("drivers")});
    }}><fieldset disabled={busy} className="grid gap-3 py-3">
      <label>Method<select className={field} value={model} onChange={e=>choose(e.target.value)}>
        {Object.entries(options).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      {["forecast","retention","benchmark","worldbank"].includes(model)&&column(model==="retention"?"Purchase revenue":"Measure","target")}
      {["forecast","retention"].includes(model)&&column("Transaction date","date")}
      {model==="retention"&&column("Customer ID","customer")}
      {model==="forecast"&&<>
        <p>Select up to five drivers with meaningful monthly totals. Use at least 12 complete months.</p>
        <div className="flex max-h-40 flex-wrap gap-3 overflow-auto">{columns.map(c=><label key={c.id}><input type="checkbox" name="drivers" value={c.id}/> {c.name}</label>)}</div>
        <label>Monthly change across drivers (%)<input required className={field} name="growth" type="number" min="-100" max="100" step="any" defaultValue="0"/></label>
      </>}
      {model==="worldbank"&&<>
        <p>Use annual growth percentages (5 means 5%) for the selected year only. All nonblank rows are averaged. Only country, sector and year go to the World Bank.</p>
        <label>Country code<input className={field} required pattern="[A-Za-z]{3}" name="country" placeholder="IND"/></label>
        <label>Year<input className={field} required type="number" min="1961" max={new Date().getFullYear()} name="year"/></label>
        <label>Annual value added growth<select name="sector" className={field}>
          <option value="NV.IND.MANF.KD.ZG">Manufacturing</option>
          <option value="NV.IND.TOTL.KD.ZG">Industry including construction</option>
          <option value="NV.SRV.TOTL.KD.ZG">Services</option>
          <option value="NV.AGR.TOTL.KD.ZG">Agriculture, forestry and fishing</option>
        </select></label>
      </>}
      {model==="benchmark"&&<>
        <label>Industry mean<input className={field} required type="number" step="any" name="reference"/></label>
        <label>Publication, industry and period<input required maxLength={240} className={field} name="source"/></label>
      </>}
      {model==="relationships"&&<p>Checks first-row headings and overlapping keys in visible XLSX sheets. Suggestions leave the workbook unchanged.</p>}
      {model==="versions"&&<p>Copy a historical table into a new project for review. Analysis history remains with the original.</p>}
      <Button type="submit">{busy?"Working…":model==="versions"?"List versions":"Run analysis"}</Button>
    </fieldset></form>
    <div aria-live="polite" className="space-y-2 break-words">{error&&<p role="alert">{error}</p>}
      {lines.map((line,i)=><p key={i}>{line} {model==="versions"&&!line.startsWith("Data copied")&&<button type="button" className="underline" disabled={busy} onClick={()=>{if(window.confirm("Copy this version into a new project?"))void run({model:"restore",snapshot:line});}}>Restore copy</button>}</p>)}
    </div>
  </details>;
}
