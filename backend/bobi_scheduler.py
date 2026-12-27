"""One scheduled pass. Run independently of the web process with server-only credentials."""
import os
import smtplib
import ssl
import tempfile
import time
import uuid
from email.message import EmailMessage
from hashlib import sha256
from pathlib import Path

import httpx
from analyst_engine.hosted import AESGCM, AnalysisEngine, ProjectStore, pack, unpack
from bobi_consulting import Consulting
from bobi_monitor import refresh
from bobi_sources import fetch


def mail(address):
    message=EmailMessage()
    message["From"]=os.environ["BOBI_SENDER"]
    message["To"]=address
    message["Subject"]="BOBI source monitoring update"
    message.set_content("A monitored source changed or needs attention. Sign in to BOBI and open Source monitoring to review it.")
    with smtplib.SMTP("smtp-relay.brevo.com",587,timeout=15) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(os.environ["BOBI_SMTP_LOGIN"],os.environ["BOBI_SMTP_PASSWORD"])
        smtp.send_message(message)


def process(ws,owner,now):
    changed=False
    alerts=[]
    for p in ws.store.list(owner):
        m=p.get("monitor")
        if not m or not m.get("background") or p["stage"]!="ready":
            continue
        if now>=m["due"]:
            refresh(ws,owner,p,m,fetch,now)
            ws.store.save(p)
            changed=True
        if m.get("pending"):
            alerts.append(p)
    return changed,alerts


def tick(client,cipher,owner):
    table="/rest/v1/bobi_workspaces"
    query={"owner":"eq."+owner}
    rows=client.get(table,params=query).raise_for_status().json()
    if not rows:
        return
    row=rows[0]
    query["revision"]="eq."+row["revision"]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        unpack(root,cipher,owner,row["payload"])
        engine=AnalysisEngine(root)
        try:
            engine.db.execute("SET threads=1")
            engine.db.execute("SET memory_limit='96MB'")
            ws=Consulting(engine,ProjectStore(root))
            changed,alerts=process(ws,owner,int(time.time()))
        finally:
            engine.close()

        def save():
            payload=pack(root,cipher,owner)
            if len(payload)>12000000:
                raise ValueError("Workspace full")
            revision=str(uuid.uuid4())
            saved=client.patch(table,params=query,json={"payload":payload,"revision":revision},
                               headers={"Prefer":"return=representation"}).raise_for_status()
            if not saved.json():
                raise ValueError("Concurrent change")
            query["revision"]="eq."+revision
        if changed:
            save()
        if alerts:
            user=client.get("/auth/v1/admin/users/"+owner).raise_for_status().json()
            if user.get("id")==owner and user.get("email_confirmed_at") and user.get("email"):
                mail(user["email"])
                for p in alerts:
                    m=p["monitor"]
                    m.update(pending=False,notified=m["notice"]+str(m.get("snapshot")))
                    ws.store.save(p)
                save()


def main():
    url=os.environ["SUPABASE_URL"]
    secret=os.environ["WORKSPACE_SECRET"]
    if not url.startswith("https://") or len(secret)<32:
        raise ValueError("Invalid hosted configuration")
    for name,value in dict(BYTES=2000000,EXPANDED_BYTES=12000000,ROWS=15000,COLUMNS=150,CELLS=100000).items():
        os.environ["ANALYST_MAX_"+name]=str(value)
    key=os.environ["BOBI_SERVICE_ROLE_KEY"]
    cipher=AESGCM(sha256(secret.encode()).digest())
    failures=0
    with httpx.Client(base_url=url,headers={"apikey":key,"Authorization":"Bearer "+key},timeout=30) as client:
        for owner in set(os.environ["BOBI_SCHEDULE_OWNERS"].split(",")):
            try:
                tick(client,cipher,str(uuid.UUID(owner.strip())))
            except Exception as exc:
                failures+=1
                print("Scheduled check failed",type(exc).__name__)
    if failures:
        raise SystemExit(1)


if __name__=="__main__":
    main()
