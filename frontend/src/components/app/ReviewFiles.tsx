"use client";

import {useState} from "react";
import {api} from "@/lib/api";
import {Button} from "@/components/ui/Button";

type Decision={status?:string;decision_note?:string};
type Packet=Decision&{snapshot?:unknown;token?:string;note?:string};
export function ReviewFiles({project,run,review}:{project?:string;run?:string;review?:Decision}){
  const [myId,setMyId]=useState("");
  const [recipient,setRecipient]=useState("");
  const [token,setToken]=useState("");
  const [packet,setPacket]=useState<Packet>(review||{});
  const [note,setNote]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const style="mt-1 w-full rounded-input border border-line bg-surface p-3";
  async function send(action:string,approve?:boolean){
    setError("");setBusy(true);
    try{
      const result=await api.review<Packet>(action,{project,run,recipient,token,note,approve});
      setPacket(result);
      if(result.token){
        const url=URL.createObjectURL(new Blob([result.token],{type:"application/octet-stream"}));
        const a=document.createElement("a");a.href=url;a.download=project?"request.bobi":"decision.bobi";a.click();
        setTimeout(()=>URL.revokeObjectURL(url),30000);
      }
    }catch(e){setError(e instanceof Error?e.message:"Review unavailable.");}
    finally{setBusy(false);}
  }
  return <details className="my-3 w-full space-y-3 rounded-card border border-line p-4 text-left text-ui"
    onToggle={e=>{if(!project&&e.currentTarget.open&&!myId)api.identity().then(r=>setMyId(r.owner)).catch(e=>setError(e.message));}}>
    <summary className="cursor-pointer font-semibold">{project?"Briefing sign-off":"Review a shared briefing"}</summary>
    <fieldset disabled={busy} className="space-y-3">
      {project?<>
        <p>Ask the reviewer for their account ID from Home. Share the downloaded file privately. It contains the measure, KPIs, findings, limitations and note. Creating a new request replaces the previous one.</p>
        <label>Reviewer account ID<input className={style} value={recipient} onChange={e=>setRecipient(e.target.value)}/></label>
      </>:<p>Your reviewer ID · <code className="select-all break-all">{myId}</code></p>}
      <p>Files expire in seven days. Only the intended account can open them.</p>
      <label className="block">{project?"Import reviewer decision":"Open request file"}
        <input className={style} type="file" accept=".bobi" onChange={async e=>{
          const file=e.target.files?.[0];setToken("");setPacket({});setError("");
          if(file&&file.size<=500000)setToken(await file.text());else if(file)setError("File too large.");
        }}/>
      </label>
      {token&&<Button variant="secondary" onClick={()=>send(project?"apply":"open")}>{project?"Apply decision":"Read briefing"}</Button>}
      {packet.status&&<p role="status">{packet.status.replaceAll("_"," ")} · {packet.decision_note}</p>}
      {packet.snapshot!=null&&<><p>{packet.note}</p><pre className="max-h-80 overflow-auto whitespace-pre-wrap break-all text-meta">{JSON.stringify(packet.snapshot,null,2)}</pre></>}
      {(project||packet.snapshot!=null)&&<label className="block">Note<textarea className={style} maxLength={500} value={note} onChange={e=>setNote(e.target.value)}/></label>}
      {project?<Button disabled={!recipient} onClick={()=>send("request")}>Create request file</Button>:packet.snapshot!=null&&
        <div className="flex flex-wrap gap-2"><Button onClick={()=>send("respond",true)}>Approve</Button>
          <Button variant="secondary" disabled={!note.trim()} onClick={()=>send("respond",false)}>Request changes</Button></div>}
      {packet.token&&<p>Send the downloaded file to the other participant to complete the review.</p>}
    </fieldset>
    {error&&<p role="alert" className="text-down">{error}</p>}
  </details>;
}
