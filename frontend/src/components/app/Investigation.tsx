"use client";

import {useState} from "react";
import {api} from "@/lib/api";
import {Button} from "@/components/ui/Button";

export type InvestigationState={
  proposal?:{quantity?:string;names:Record<string,string>;id:string;source:string;sql:string[];periods:{label:string;start:string;end:string}[]};
  record?:string;replay?:{identical:boolean;at:string};
  details?:{stage:string;stale:boolean;review_changed:boolean};
};

export function Investigation({id,version,initial}:{id:string;version:string;initial:InvestigationState}){
  const [state,setState]=useState(initial);
  const [note,setNote]=useState({event_type:"other",start:"",end:"",scope:"",source:"",note:""});
  const [product,setProduct]=useState("");
  const [pack,setPack]=useState("general");
  const [ack,setAck]=useState(false);
  const [override,setOverride]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const {proposal,record,details}=state;
  const stage=details?.stage;
  async function run(action:string){
    setBusy(true);setError("");
    try{
      if(action==="pdf"||action==="pptx"){
        const url=URL.createObjectURL(await api.briefingPdf(id,"investigation/"+action));
        const a=document.createElement("a");a.href=url;a.download="BOBI-investigation."+action;a.click();
        setTimeout(()=>URL.revokeObjectURL(url),30000);
      }else{
        const next=await api.studio<InvestigationState>(id,action,{version,confirmed:true,
          config:{id:proposal?.id||record,stage,acknowledge:ack,override,pack,product,annotation:note}});
        setState(next);setAck(false);setOverride(false);
      }
    }catch(e){setError(e instanceof Error?e.message:"Investigation unavailable.");}
    finally{setBusy(false);}
  }
  return <details className="space-y-3 border-t border-line pt-4">
    <summary className="cursor-pointer font-semibold">Investigate a period change</summary>
    <fieldset disabled={busy} className="min-w-0 space-y-3">
      {!record&&!proposal&&<>
        <p>Use the briefing measure, recorded dates in UTC and the two most recent complete periods. Amounts use source units. Confirm these definitions to prepare a comparison.</p>
        <Button onClick={()=>run("prepare")}>Confirm definitions and prepare</Button>
      </>}
      {proposal&&<>
        <p>Compare the sum of {proposal.source}. End dates below are exclusive.</p>
        {proposal.periods.map(p=><p key={p.label}>{p.label} · {p.start} to {p.end}</p>)}
        <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all text-meta">{proposal.sql.join("\n")}</pre>
        {proposal.quantity&&<label className="block">Product for quantity analysis <select value={product} onChange={e=>setProduct(e.target.value)}>
          <option value="">Skip price and mix analysis</option>
          {Object.entries(proposal.names).map(([k,v])=><option value={k} key={k}>{v}</option>)}
        </select></label>}
        <label className="block">Industry <select className="rounded-input border border-line bg-surface p-2" value={pack} onChange={e=>setPack(e.target.value)}>
          {["general","ecommerce","fintech","travel"].map(x=><option key={x}>{x}</option>)}
        </select></label>
        <Button onClick={()=>run("begin")}>Approve comparable periods and run</Button>
      </>}
      {record&&details&&<>
        {state.replay&&<p role="status">{state.replay.identical?"Replay matched the recorded results.":"Replay differs. Review before relying on these results."} · {state.replay.at}</p>}
        <p className="font-semibold">Current step · {stage?.replaceAll("_"," ")}</p>
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-all text-meta">{JSON.stringify(details,null,2)}</pre>
        {details.stale||details.review_changed?<p>Review data changes and run a new briefing.</p>:stage==="completed"?
          <div className="flex flex-wrap gap-2">{["replay","pdf","pptx"].map(x=><Button key={x} onClick={()=>run(x)}>{x==="replay"?"Replay checks":"Download "+x.toUpperCase()}</Button>)}</div>:
          stage!=="quality_blocked"&&<>
            {stage==="context"&&<details>
              <summary>Add a dated observation</summary>
              {(["start","end","scope","source","note"] as const).map(k=><label className="block" key={k}>{k}
                <input className="my-1 block w-full rounded-input border border-line bg-surface p-2" type={k==="start"||k==="end"?"date":"text"} value={note[k]} onChange={e=>setNote({...note,[k]:e.target.value})}/>
              </label>)}
              <Button variant="secondary" onClick={()=>run("annotate")}>Save observation</Button>
            </details>}
            {(stage==="hypotheses"||stage==="present")&&<p>This step sends analysis evidence to the configured AI provider.</p>}
            <label className="block"><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/> I reviewed the step and its limitations.</label>
            {(stage==="noise_pause"||stage==="data_quality")&&<label className="block"><input type="checkbox" checked={override} onChange={e=>setOverride(e.target.checked)}/> Continue despite the flagged limitation if permitted.</label>}
            <Button disabled={!ack} onClick={()=>run("advance")}>Run this step</Button>
          </>}
      </>}
    </fieldset>
    {busy&&<p role="status">Running checks...</p>}
    {error&&<p role="alert" className="text-down">{error}</p>}
  </details>;
}
