"use client";

import {useState} from "react";
import {api,type Chart,type Dashboard} from "@/lib/api";
import {Button} from "@/components/ui/Button";
import {ChartView,DataTable} from "./parts";

type View = Record<string,string>;
type Result = {views:Record<string,View>;chart:Chart;matched:number;omitted:number;groups:number;count:number;columns:string[];rows:string[][]};
const field="mt-1 block w-full rounded-input border border-line bg-surface p-3";

export function DashboardExplorer({id,data}:{id:string;data:Dashboard}){
  const [config,setConfig]=useState<View>({operation:"count"});
  const [views,setViews]=useState(data.views||{});
  const [name,setName]=useState("");
  const [output,setOutput]=useState<Result>();
  const [drill,setDrill]=useState(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");

  function update(key:string,v:string){
    setConfig({...config,[key]:v});
    setOutput(undefined);
    setError("");
  }
  function column(label:string,key:string){
    return <label>{label}
      <select className={field} value={config[key]||""} onChange={e=>update(key,e.target.value)}>
        <option value="">Choose column</option>
        {data.columns?.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
      </select>
    </label>;
  }
  async function run(action="chart",index=0){
    setBusy(true);setError("");
    try{
      const result=await api.studio<Result>(id,action,{config:{...config,drill:index},confirmed:true,message:name.trim(),version:data.version});
      setViews(result.views);
      setOutput(action==="remove-chart"?undefined:result);
      setDrill(index);
      if(action==="remove-chart")setName("");
    } catch(e){setError(e instanceof Error?e.message:"Unable to build this chart.");}
    finally{setBusy(false);}
  }
  return <details className="surface min-w-0 space-y-4 rounded-card p-5 text-ui lg:col-span-2">
    <summary className="cursor-pointer font-semibold">Explore data and build a chart</summary>
    <p>Uses all reviewed rows, including orders excluded from Insights. Filters below apply only to this chart.</p>
    <fieldset disabled={busy} className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {Object.keys(views).map(v=><Button key={v} variant="secondary" onClick={()=>{setName(v);setConfig(views[v]);setOutput(undefined);}}>{v}</Button>)}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {column("Group by","group")}
        <label>Metric<select className={field} value={config.operation} onChange={e=>update("operation",e.target.value)}>
          <option value="count">Row count</option><option value="sum">Sum</option><option value="average">Average</option>
        </select></label>
        {config.operation!=="count"?column("Amount","measure"):<span/>}
        {column("Date column","date")}
        {["start","end"].map(k=><label key={k}>{k==="start"?"From":"Through"}<input className={field} type="date" value={config[k]||""} onChange={e=>update(k,e.target.value)}/></label>)}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={()=>run()}>Build chart</Button>
        <input className="rounded-input border border-line bg-surface p-2" aria-label="View name" placeholder="View name" maxLength={60} value={name} onChange={e=>setName(e.target.value)}/>
        <Button variant="secondary" disabled={!name.trim()} onClick={()=>run("save-chart")}>{Object.hasOwn(views,name.trim())?"Update view":"Save view"}</Button>
        {Object.hasOwn(views,name.trim())&&<Button variant="ghost" onClick={()=>run("remove-chart")}>Remove view</Button>}
      </div>
      {output&&<>
        <h3 className="text-body font-semibold">{output.chart.title}</h3>
        <p>{output.matched} matching rows · {output.omitted} unreadable rows · Showing {output.chart.x.length} of {output.groups} groups</p>
        <ChartView chart={output.chart} height={280}/>
        <label className="block">Inspect contributing rows<select className={field} value={drill} onChange={e=>run("chart",Number(e.target.value))}>
          {output.chart.x.map((v,i)=><option value={i} key={i}>{v} · {output.chart.series[0].labels?.[i]}</option>)}
        </select></label>
        <p>Showing {output.rows.length} of {output.count} contributing rows</p>
        <DataTable columns={output.columns} rows={output.rows} className="max-h-80" caption="Contributing rows"/>
      </>}
    </fieldset>
    {busy&&<p role="status">Calculating...</p>}
    {error&&<p role="alert" className="text-down">{error}</p>}
  </details>;
}
