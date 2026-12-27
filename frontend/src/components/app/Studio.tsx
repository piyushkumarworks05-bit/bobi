"use client";

import {useState, type FormEvent} from "react";
import {Models} from "./Models";
import {ReviewFiles} from "./ReviewFiles";
import {Investigation,type InvestigationState} from "./Investigation";
import {api} from "@/lib/api";
import {Button} from "@/components/ui/Button";

type Column = {id:string;name:string;number?:boolean;binary?:boolean};
type Mapping = {measure?:string;date?:string;date_format?:string;customer?:string;quantity?:string;dimensions?:string[];measure_kind?:string};
type Forecast = {horizon:number[];bands:([number,number]|null)[];method:string;through:string;unit:string;mae:number;baseline:number[];backtest:{period:string;estimate:number;observed:number}[]};
type Output = {generated_at?:string;narrative?:{paragraphs:{text:string;cites:string[]}[];label:string};
  verification?:{status:string}; findings?:{text:string;options?:{label:string;text?:string}[]}[];
  kpis?:{label:string;display:string}[];message?:string;honesty?:string[];forecast?:Forecast;
};
type Message = {role:string;text?:string;reply?:Output};
type Setup = {review:{status:string;decision_note?:string};investigation:InvestigationState;strategy:{day:number;text:string}[];days:number[];table: {suggested:Mapping;measures:Column[];dates:Column[];customers:Column[];dimensions:Column[];quantities:Column[]};
  columns:Column[];context:Record<string,string>;saved?:{mapping:Mapping;context:Record<string,string>};
  note:string;messages:Message[];brief:Output;forecast?:Forecast};

const field="mt-1 block w-full rounded-input border border-line bg-surface p-3 text-ui";
const modes = {profile:"Data profile",audit:"Version history",brief:"Business briefing",events:"Event investigation",patterns:"Seasonality and cohorts",correlations:"Correlations",drivers:"Drivers",compare:"Compare groups",outliers:"Outliers",experiment:"A/B test",funnel:"Conversion funnel"};

function Projection({f}:{f:Forecast}) {
  const [swing,setSwing]=useState(10);
  const [length,setLength]=useState(3);
  const [cost,setCost]=useState(0);
  const [variable,setVariable]=useState(0);
  const [opening,setOpening]=useState(0);
  const [growth,setGrowth]=useState(0);
  const [finance,setFinance]=useState(false);
  const estimates=f.horizon.slice(0,length);
  const net=estimates.map((n,i)=>n*((1+growth/100)**(i+1))*(1-variable/100)-cost);
  const format=(n:number)=>n.toLocaleString(undefined,{maximumFractionDigits:2});
  return <div className="space-y-3 rounded-input border border-line p-4">
    <h3 className="font-semibold">Forecast and scenarios</h3>
    <p>{f.method} through {f.through}. Mean absolute error on the last three one-step predictions was {format(f.mae)}.</p>
    <label>Periods ahead <select className={field} value={length} onChange={e=>setLength(Number(e.target.value))}>{[3,6,12].map(n=><option key={n}>{n}</option>)}</select></label>
    <label>Scenario change ±{swing}%<input className="block w-full" type="range" min="0" max="50" value={swing} onChange={e=>setSwing(Number(e.target.value))}/></label>
    <div className="overflow-auto"><table className="w-full text-right tabular-nums"><thead><tr><th>Period</th><th>Lower</th><th>Baseline</th><th>Upper</th><th>Historical error range</th></tr></thead>
    <tbody>{estimates.map((n,i)=><tr key={i}><td>{f.unit} +{i+1}</td>{[-1,0,1].map(m=><td key={m}>{format(n+m*Math.abs(n)*swing/100)}</td>)}<td>{f.bands[i]?.map(format).join(" to ")||"Insufficient history"}</td></tr>)}</tbody></table></div>
    <p>Scenarios reflect your selected percentage. They do not estimate statistical confidence.</p>
    <p>Ranges use the 90th percentile of absolute errors at each horizon with at least nine calibration observations. Future coverage can differ.</p>
    <label className="block"><input type="checkbox" checked={finance} onChange={e=>setFinance(e.target.checked)}/> This measure is revenue. Model operating cash flow.</label>
    {finance&&<div className="space-y-3">
      <p>Assumes same-period collections and payments. Excludes taxes, financing, capital expenditure and working capital changes.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label>Opening cash<input className={field} type="number" value={opening} onChange={e=>setOpening(+e.target.value)}/></label>
        <label>Fixed costs per period<input className={field} type="number" value={cost} onChange={e=>setCost(Math.max(0,+e.target.value))}/></label>
        <label>Variable cost %<input className={field} type="number" value={variable} onChange={e=>setVariable(Math.min(100,Math.max(0,+e.target.value)))}/></label>
        <label>Extra growth per period %<input className={field} type="number" value={growth} onChange={e=>setGrowth(Math.min(100,Math.max(-100,+e.target.value)))}/></label>
      </div>
      <p>Break-even revenue per period · {variable<100?format(cost/(1-variable/100)):"No contribution margin"}</p>
      <table className="w-full text-right"><thead><tr><th>Period</th><th>Operating cash flow</th><th>Closing cash</th></tr></thead><tbody>
      {net.map((n,i)=><tr key={i}><td>{i+1}</td><td>{format(n)}</td><td>{format(opening+net.slice(0,i+1).reduce((a,b)=>a+b,0))}</td></tr>)}
      </tbody></table>
    </div>}
    <details><summary>Historical validation</summary>{f.backtest.map(b=><p key={b.period}>{b.period} · predicted {format(b.estimate)} · actual {format(b.observed)}</p>)}</details>
  </div>;
}

function Result({value}:{value:Output}) {
  return <div className="space-y-3 text-ui">
    {value.verification && <p className="font-semibold">Engine checks · {value.verification.status}</p>}
    {value.message && <p>{value.message}</p>}
    {value.kpis?.length ? <div className="grid gap-3 sm:grid-cols-2">{value.kpis.map((k,i)=><div key={i} className="border-l-2 border-line pl-3">{k.label}<strong className="block text-body">{k.display}</strong></div>)}</div> : null}
    {value.findings?.map((f,i)=><div key={i}><p>{f.text}</p>{f.options?.map((o,j)=><p className="text-fg-2" key={j}>{o.label} · {o.text}</p>)}</div>)}
    {value.honesty?.map((line,i)=><p className="text-meta text-fg-2" key={i}>{line}</p>)}
    {value.forecast && <Projection f={value.forecast}/>}
    <details><summary className="cursor-pointer">Evidence and calculations</summary><pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-all text-meta">{JSON.stringify(value,null,2)}</pre></details>
  </div>;
}

export function Studio({id,version}:{id:string;version:string}) {
  const [setup,setSetup]=useState<Setup>();
  const [mode,setMode]=useState("brief");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [output,setOutput]=useState<Output>();
  const [messages,setMessages]=useState<Message[]>([]);
  const [question,setQuestion]=useState("");
  async function work(fn:()=>Promise<void>){
    setBusy(true);setError("");
    try {await fn();} catch(e){setError(e instanceof Error ? e.message : "Analysis unavailable.");}
    finally {setBusy(false);}
  }
  async function load(){
    const data=await api.studio<Setup>(id,"setup",{version});
    setSetup(data);setMessages(data.messages);
    if(data.brief.verification)setOutput({...data.brief,forecast:data.forecast});
  }
  async function download(){
    const url=URL.createObjectURL(await api.briefingPdf(id));
    const a=document.createElement("a");a.href=url;a.download="Business briefing.pdf";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  async function chat(action:string){
    const result=await api.studio<{messages:Message[]}>(id,action,{version,confirmed:true,message:question});
    setMessages(result.messages);setQuestion("");
  }
  function run(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    const form=new FormData(e.currentTarget);
    const v=(name:string)=>String(form.get(name)||"");
    const many=(name:string)=>form.getAll(name).map(String);
    const cols=many("columns");
    const cfg:Record<string,object>={
      events:{when:v("when")},
      brief:{measure:v("measure"),measure_kind:v("kind"),date:v("date")||null,date_format:v("date")?v("format"):null,
        dimensions:cols,customer:v("customer")||null,quantity:v("quantity")||null},
      compare:{group:v("group"),value:v("measure"),value_kind:v("kind")},
      drivers:{target:v("measure"),target_kind:v("kind"),predictors:cols.map(column=>({column,kind:setup?.columns.find(c=>c.id===column)?.number?"number":"category"}))},
      experiment:{group:v("group"),control:v("control"),primary:{column:v("measure"),kind:v("kind")},user:v("customer")||null},
      funnel:{steps:many("step").filter(Boolean),user:v("customer")||null}
    };
    const context=mode==="brief"?{...setup?.context,goal:v("goal"),currency:v("currency"),period:v("period")}:{};
    setOutput(undefined);
    void work(async()=>{
      const result=await api.studio<Output>(id,mode,{version,confirmed:true,context,message:v("event"),config:cfg[mode]||{columns:cols}});
      if(mode==="brief")await load();
      setOutput(result);
    });
  }
  const t=setup?.table;
  const mapped=setup?.saved?.mapping||t?.suggested;
  const ctx=setup?.saved?.context||setup?.context;
  const columns=setup?.columns||[];
  const select=(label:string,name:string,items:Column[],selected?:string,required=false)=>
    <label>{label}<select name={name} required={required} className={field} defaultValue={selected||""}><option value="">{required?"Choose a column":"None"}</option>
      {items.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>;
  const pick=(name:string,items:string[],selected?:string)=><select className={field} name={name} defaultValue={selected}>
    {items.map(s=><option key={s} value={s}>{s.replaceAll("_"," ")}</option>)}</select>;
  const brief=mode==="brief";
  return <details className="surface min-w-0 space-y-4 rounded-card p-5 text-ui" onToggle={e=>{if(e.currentTarget.open&&!setup&&!busy)void work(load);}}>
    <summary className="cursor-pointer font-semibold">Business briefing and advanced analysis</summary>
    {setup&&t&&<>
      <Models key={version} id={id} version={version} columns={columns}/>
      <label>Analysis<select disabled={busy} className={field} value={mode} onChange={e=>{
        setMode(e.target.value);setError("");setOutput(e.target.value==="brief"&&setup.brief.verification?{...setup.brief,forecast:setup.forecast}:undefined);
      }}>{Object.entries(modes).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <p className="text-fg-2">{setup.note} Order exclusions in Insights are not applied here.</p>
      <form key={mode} onSubmit={run}><fieldset disabled={busy} className="grid min-w-0 gap-4 sm:grid-cols-2">
        {brief&&<>
          <label>Goal{pick("goal",["understand_performance","grow_revenue","cut_costs","keep_customers"],ctx?.goal)}</label>
          <label>Period{pick("period",["auto","month","week"],ctx?.period)}</label>
          {select("Measure","measure",t.measures,mapped?.measure,true)}
          <label>Measure type{pick("kind",["money","number"],mapped?.measure_kind)}</label>
          <label>Currency code<input className={field} maxLength={8} name="currency" defaultValue={ctx?.currency}/></label>
          {select("Date","date",t.dates,mapped?.date)}
          <label>Date format{pick("format",["iso","dmy","mdy"],mapped?.date_format)}</label>
          {select("Quantity","quantity",t.quantities,mapped?.quantity)}
          <p className="sm:col-span-2 text-meta">Running again replaces the current briefing and clears its follow-up conversation and milestone checks.</p>
        </>}
        {["experiment","compare","drivers"].includes(mode)&&<>
          {select("Outcome","measure",columns,undefined,true)}
          <label>Outcome type{pick("kind",mode==="compare"?["number","category"]:["number","binary"])}</label>
          {mode!=="drivers"&&select("Group","group",columns,undefined,true)}
          {mode==="experiment"&&<label>Control group value<input required name="control" className={field}/></label>}
        </>}
        {mode==="funnel"&&[1,2,3,4].map(n=><div key={n}>{select("Step "+n,"step",columns,undefined,n<=2)}</div>)}
        {["brief","experiment","funnel"].includes(mode)&&select("Customer ID","customer",brief?t.customers:columns,brief?mapped?.customer:undefined)}
        {["brief","drivers","correlations","outliers"].includes(mode)&&<div className="sm:col-span-2">
          <p>{brief?"Group by up to three dimensions":mode==="drivers"?"Predictors":"Numeric columns"}</p>
          <div className="mt-2 flex max-h-44 flex-wrap gap-3 overflow-auto">{(brief?t.dimensions:columns).map(c=>
            <label key={c.id}><input type="checkbox" name="columns" value={c.id} defaultChecked={brief&&mapped?.dimensions?.includes(c.id)}/> {c.name}</label>)}</div>
        </div>}
        {mode==="events"&&<>
          <label>Event date<input type="date" className={field} name="when"/></label>
          <label>Event description<input name="event" maxLength={80} className={field} placeholder="Leave blank to review saved events"/></label>
          <p className="sm:col-span-2">Compare events with the two most recent periods in a confirmed briefing. Timing alone does not establish cause.</p>
        </>}
        {mode==="patterns"&&<p>Uses the last confirmed briefing setup. Include a date and customer ID for cohort analysis.</p>}
        <Button type="submit">{busy?"Working...":"Confirm and run"}</Button>
      </fieldset></form>
      {output&&<Result value={output}/>}
      {output&&["audit","profile"].includes(mode)&&<Button variant="secondary" onClick={()=>{
        const url=URL.createObjectURL(new Blob([JSON.stringify(output,null,2)],{type:"application/json"}));
        const a=document.createElement("a");a.href=url;a.download=mode+".json";a.click();
        setTimeout(()=>URL.revokeObjectURL(url),30000);
      }}>Download JSON</Button>}
      {brief&&output&&<>
        {output.verification?.status==="VERIFIED"&&<Investigation key={output.generated_at} id={id} version={version} initial={setup.investigation}/>}
        {output.verification?.status==="VERIFIED"&&<ReviewFiles key={"review"+output.generated_at} project={id} run={output.generated_at} review={setup.review}/>}
        {!!setup.strategy?.length && <div className="space-y-3 border-t border-line pt-4">
          <h3 className="font-semibold">Suggested 90-day plan</h3>
          {setup.strategy.map(step=><label key={step.day} className="flex items-start gap-3">
            <input className="mt-1" type="checkbox" disabled={busy} checked={setup.days.includes(step.day)} onChange={e=>{
              const days=e.target.checked?[...setup.days,step.day]:setup.days.filter(d=>d!==step.day);
              void work(async()=>{
                await api.studio(id,"progress",{confirmed:true,version,config:{days,run:setup.brief.generated_at}});
                setSetup({...setup,days});
              });
            }}/><span><strong>Day {step.day}</strong> · {step.text}</span>
          </label>)}
        </div>}
        {!output.forecast&&<p className="text-meta">Forecasts require 12 consecutive complete periods and a verified briefing.</p>}
        {output.verification?.status==="VERIFIED"&&<details className="space-y-3">
          <summary className="cursor-pointer font-semibold">AI executive summary</summary>
          {output.narrative&&<>
            <p className="text-meta">{output.narrative.label}</p>
            {output.narrative.paragraphs.map((p,i)=><p key={i}>{p.text} <small>Sources: {p.cites.join(", ")}</small></p>)}
            {!output.narrative.paragraphs.length&&<p>No paragraphs passed the engine checks.</p>}
          </>}
          <p>Send the business name, goal, finding titles, text and figures to the configured AI provider. Review the findings for sensitive information first.</p>
          <Button disabled={busy} onClick={()=>work(async()=>{
            const result=await api.studio<Output>(id,"summary/chat",{version,confirmed:true,config:{run:output.generated_at}});
            setOutput({...output,...result});
            setSetup({...setup,brief:{...setup.brief,...result}});
          })}>Share findings and generate summary</Button>
        </details>}
        <Button disabled={busy} variant="secondary" onClick={()=>work(download)}>Download briefing PDF</Button>
        <div className="space-y-3 border-t border-line pt-4">
          <h3 className="font-semibold">Ask about this briefing</h3>
          {messages.map((m,i)=>m.reply?<Result key={i} value={m.reply}/>:<p key={i} className="font-semibold">{m.text}</p>)}
          <input aria-label="Briefing question" placeholder="What changed?" value={question} maxLength={500} onChange={e=>setQuestion(e.target.value)} className={field}/>
          <Button disabled={busy||!question.trim()} onClick={()=>work(()=>chat("chat"))}>Ask</Button>
          <Button disabled={busy||!messages.length} variant="ghost" onClick={()=>work(()=>chat("clear"))}>Clear conversation</Button>
        </div>
      </>}
    </>}
    {busy&&<p role="status">Checking project data...</p>}
    {error&&<p className="text-down" role="alert">{error}</p>}
  </details>;
}
