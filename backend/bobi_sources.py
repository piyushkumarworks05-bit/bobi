"""Owner-restricted source snapshots. No user-supplied database credentials."""
import json
import os
from fastapi import Request
from starlette.concurrency import run_in_threadpool
from analyst_engine import dbsource, remote
from analyst_engine.errors import EngineError
from analyst_engine.product.routes import _body, upload_limit
from analyst_engine.product.service import ApiFailure


def available(owner):
    # Server-side map from Supabase user IDs to named [connection,schema,table] triples.
    entries = json.loads(os.getenv("BOBI_SOURCE_ACCESS","{}")).get(owner,{})
    return {name:target for name,target in entries.items()
            if isinstance(target,list) and len(target)==3 and target[0] in dbsource.connections()}


import bobi_monitor


def fetch(service,owner,body):
    maximum=min(2_000_000,upload_limit())
    name=body.get("source")
    try:
        if name:
            target=available(owner).get(name)
            if not target:
                raise ApiFailure(404,"Source unavailable.")
            data,filename,truncated=dbsource.fetch(*target,maximum)
            if truncated:
                raise ApiFailure(413,"Table exceeds the import limit. Choose a smaller view.")
            service.header=True
        else:
            if os.getenv("ANALYST_ALLOW_LOCAL_URLS")=="1":
                raise ApiFailure(503,"Public imports are disabled for this server.")
            data,filename=remote.fetch(body.get("url",""),maximum,timeout=12)
            service.header={"yes":True,"no":False}.get(body.get("header"))
            service.sheet=body.get("sheet") or None
    except (EngineError,ValueError,OSError) as exc:
        raise ApiFailure(422,"Cannot import this source. Check sharing, file format and size.") from exc
    if not data or len(data)>maximum:
        raise ApiFailure(422,"Choose a nonempty dataset under 2 MB.")
    return data,filename


def connect(app):
    bobi_monitor.connect(app,fetch)
    @app.get("/api/v1/projects/sources/catalog")
    async def catalog(request: Request):
        return {"sources":sorted(available(request.state.verified_owner))}

    @app.post("/api/v1/projects/{project_id}/source")
    async def source(project_id: str, request: Request):
        body = await _body(request,{"monitor":("bool",False),"url":("text",False),"source":("text",False),
                                    "header":("text",False),"sheet":("text",False)})
        owner=request.state.verified_owner
        service=request.state.workspace

        def run():
            with app.state.gate.slot(owner):
                project=service._get(project_id,owner)
                if project["stage"] not in ("empty","failed"):
                    raise ApiFailure(409,"Create a new project for another snapshot.")
                data,filename=fetch(service,owner,body)
                result=service.upload(project_id,owner,data,filename)
                if body.get("monitor") and result["status"]!="failed":
                    bobi_monitor.remember(service,owner,project_id,body,data)
                return result
        return await run_in_threadpool(run)
