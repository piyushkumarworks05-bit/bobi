"use client";
import Link from "next/link";
import {useEffect,useState} from "react";
import {api,type Monitor} from "@/lib/api";
import {Button} from "@/components/ui/Button";

export function Monitors(){
  const [items,setItems]=useState<Monitor[]>([]);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    let live=true;
    async function poll(){
      if(document.hidden)return;
      try{
        const {items}=await api.monitors();
        if(!live)return;
        setItems(items);
        const due=items.find(x=>x.ready);
        if(due){
          await api.monitor(due.id,"due");
          const snapshot=await api.monitors();
          if(live)setItems(snapshot.items);
        }
      }catch(e){if(live)setError(e instanceof Error?e.message:"Refresh unavailable.");}
    }
    void poll();
    const timer=setInterval(poll,15*60*1000);
    return ()=>{live=false;clearInterval(timer);};
  },[]);
  async function update(id:string,action:string){
    setBusy(true);setError("");
    try{
      await api.monitor(id,action);
      setItems((await api.monitors()).items);
    }catch(e){setError(e instanceof Error?e.message:"Refresh failed.");}
    finally{setBusy(false);}
  }
  if(!items.length)return null;
  return <details className="mx-5 mb-4 rounded-card border border-line p-4 text-ui">
    <summary className="cursor-pointer font-semibold">Source monitoring · {items.filter(i=>i.notice).length} updates</summary>
    {items.map(item=><div key={item.id} className="mt-3 space-y-2">
      <p>{item.name} · Next check after {new Date(item.due*1000).toLocaleString()}</p>
      <p>{item.notice} {item.snapshot&&<Link className="underline" href={"/app/p/"+item.snapshot}>Review snapshot</Link>}</p>
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy} variant="secondary" onClick={()=>update(item.id,"check")}>Check now</Button>
        <Button disabled={busy} variant="secondary" onClick={()=>update(item.id,item.background?"unsubscribe":"subscribe")}>{item.background?"Disable scheduled emails":"Request daily background checks and email alerts"}</Button>
        {item.background&&<p>Requested for your verified account email. Delivery requires a configured server scheduler.</p>}
        {item.notice&&<Button disabled={busy} variant="ghost" onClick={()=>update(item.id,"dismiss")}>Dismiss</Button>}
        <Button disabled={busy} variant="ghost" onClick={()=>update(item.id,"stop")}>Stop monitoring</Button>
      </div>
    </div>)}
    {error&&<p role="alert" className="text-down">{error}</p>}
  </details>;
}
