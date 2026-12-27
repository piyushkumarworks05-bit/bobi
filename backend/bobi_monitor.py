"""Opt-in source polling. No workspace credentials are retained by a worker."""
import time
from hashlib import sha256
from fastapi import Request
from starlette.concurrency import run_in_threadpool
from analyst_engine.product.service import ApiFailure
from analyst_engine.product.routes import _body


def remember(ws,owner,pid,body,data):
    p=ws._get(pid,owner)
    p["monitor"]={"source":body,"digest":sha256(data).hexdigest(),"due":int(time.time())+86400,
                  "notice":"","snapshot":None}
    ws.store.save(p)


def connect(app,fetch):
    @app.get("/api/v1/projects/monitor/status/all")
    def status(request:Request):
        owner=request.state.verified_owner
        now=time.time()
        return {"items":[{"id":p["project_id"],"name":p["name"],"due":m["due"],
                          "ready":p["stage"]=="ready" and m["due"]<=now,
                          "background":m.get("background",False),"notice":m["notice"],"snapshot":m["snapshot"]}
                         for p in request.state.workspace.store.list(owner) if (m:=p.get("monitor"))]}

    @app.post("/api/v1/projects/{project_id}/monitor")
    async def update(project_id:str,request:Request):
        body=await _body(request,{"action":("text",True)})
        owner=request.state.verified_owner
        ws=request.state.workspace
        action=body["action"]
        def run():
            with app.state.gate.slot(owner):
                p=ws._get(project_id,owner)
                m=p.get("monitor")
                if not m:
                    raise ApiFailure(404,"This source has no active monitor.")
                now=int(time.time())
                if action=="stop":
                    del p["monitor"]
                elif action=="dismiss":
                    m.update(notice="",snapshot=None,pending=False)
                elif action in ("due","check"):
                    ws._ready(project_id,owner)
                    if action=="due" and now<m["due"]:
                        return {"updated":False}
                    if now-m.get("checked",0)<60:
                        raise ApiFailure(429,"Wait a minute before checking this source again.")
                    refresh(ws,owner,p,m,fetch,now)
                elif action in ("subscribe","unsubscribe"):
                    m["background"]=action=="subscribe"
                    m.pop("pending",None)
                else:
                    raise ApiFailure(422,"Unknown monitor action.")
                ws.store.save(p)
                return {"updated":True}
        return await run_in_threadpool(run)


def refresh(ws,owner,p,m,fetch,now):
    m.update(due=now+86400,checked=now)
    try:
        data,filename=fetch(ws,owner,m["source"])
    except ApiFailure:
        m["notice"]="Refresh failed. Check the source and access permissions."
    else:
        digest=sha256(data).hexdigest()
        if digest!=m["digest"]:
            pid=ws.create(owner,p["name"][:145]+" · "+time.strftime("%Y-%m-%d",time.gmtime(now)),
                          p.get("business_type","other"),p.get("goal") or "Review new data")["project_id"]
            ws.header={"yes":True,"no":False}.get(m["source"].get("header"),True if m["source"].get("source") else None)
            ws.sheet=m["source"].get("sheet") or None
            result=ws.upload(pid,owner,data,filename)
            if result["status"]=="failed":
                raise ApiFailure(422,"The changed file needs new import settings.")
            rows=ws._get(pid,owner)["rows"]
            m.update(snapshot=pid,digest=digest,notice=f"New data awaiting review. {rows} rows before review.")
        elif not m.get("snapshot"):
            m["notice"]="Source unchanged."

    if m.get("background") and (m.get("snapshot") or m["notice"].startswith("Refresh failed")):
        if m.get("notified") != m["notice"]+str(m.get("snapshot")):
            m["pending"]=True
    elif not m.get("snapshot"):
        m.pop("pending",None)
        m.pop("notified",None)
