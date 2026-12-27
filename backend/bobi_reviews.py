"""Encrypted, recipient-bound briefing review files without shared workspace access."""
import base64
import json
import os
from uuid import uuid4, UUID

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import Request
from pydantic import BaseModel, Field
from analyst_engine.consult import review,service
from analyst_engine.errors import EngineError
from analyst_engine.product.service import ApiFailure,owner_actor


def cipher():
    raw=HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=b"bobi/briefing-review/v1").derive(
        os.environ["WORKSPACE_SECRET"].encode())
    return Fernet(base64.urlsafe_b64encode(raw))


class Review(BaseModel):
    project: str=""
    recipient: str=""
    note: str=Field(default="",max_length=500)
    token: str=Field(default="",max_length=500000)
    approve: bool|None=None
    run: str=""


def seal(packet):
    token=cipher().encrypt(json.dumps(packet).encode()).decode()
    if len(token)>500000:
        raise ApiFailure(413,"The briefing exceeds the review size limit.")
    return token


def opened(token,kind,owner):
    try:
        packet=json.loads(cipher().decrypt(token.encode(),ttl=7*86400))
    except (InvalidToken,ValueError) as exc:
        raise ApiFailure(422,"Review file invalid or expired.") from exc
    if packet["recipient"]!=owner or packet["kind"]!=kind:
        raise ApiFailure(403,"This file belongs to a different review or account.")
    return packet


def connect(app):
    @app.get("/api/v1/projects/reviews/identity/me")
    def identity(request:Request):
        return {"owner":request.state.verified_owner}

    @app.post("/api/v1/projects/reviews/files/{action}")
    def files(action:str,body:Review,request:Request):
        owner=request.state.verified_owner
        ws=request.state.workspace
        if action in ("open","respond"):
            data=opened(body.token,"request",owner)
            if action=="open":
                return {"snapshot":data["snapshot"],"note":data["note"]}
            if body.approve is None:
                raise ApiFailure(422,"Approve or return the briefing.")
            return {"token":seal({"recipient":data["sender"],"sender":owner,"kind":"response",
                                  "request":data["request"],"project":data["project"],
                                  "approve":body.approve,"note":body.note})}
        project=ws._ready(body.project,owner)
        key=project.get("analysis",{}).get("project")
        if not key:
            raise ApiFailure(409,"Run the briefing first.")
        try:
            if action=="request":
                try:
                    reviewer=str(UUID(body.recipient))
                except ValueError as exc:
                    raise ApiFailure(422,"Enter the reviewer account ID.") from exc
                if reviewer==owner:
                    raise ApiFailure(422,"Select another account.")
                b=service.latest_briefing(ws.engine,key)
                if b["generated_at"]!=body.run:
                    raise ApiFailure(409,"Briefing changed. Refresh before sharing.")
                info=review.request(ws.engine,key,owner_actor(owner),body.note)
                nonce=str(uuid4())
                project["invitation"]={"request":nonce,"reviewer":reviewer}
                ws.store.save(project)
                snapshot={"time":b["generated_at"],"measure":b["measure"],"kpis":b["kpis"],
                          "findings":[f["text"] for f in b["findings"]],"limits":b["honesty"]}
                return {"status":info["status"],"token":seal({"kind":"request","request":nonce,
                        "recipient":reviewer,"sender":owner,"project":body.project,"note":body.note,
                        "snapshot":snapshot})}
            if action=="apply":
                data=opened(body.token,"response",owner)
                if data["project"]!=body.project or project.get("invitation")!={"request":data["request"],"reviewer":data["sender"]}:
                    raise ApiFailure(409,"The response is not for the current request.")
                info=review.decide(ws.engine,key,owner_actor(data["sender"]),data["approve"],data["note"])
                project.pop("invitation",None)
                ws.store.save(project)
                return info
        except EngineError as exc:
            raise ApiFailure(422,str(exc)) from exc
        raise ApiFailure(404,"Unknown review action.")
