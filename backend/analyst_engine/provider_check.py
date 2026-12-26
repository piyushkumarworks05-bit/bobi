"""Temporary deployment check using synthetic inputs only."""
import json
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
import httpx
from .analysis.providers import _provider


def check(name):
    status = []
    def observe(response):
        status.append(response.status_code)
    try:
        p = _provider(name)
        p.retries = 0
        p.output_limit = 1024
        with httpx.Client(event_hooks={"response": [observe]}) as client:
            p.client = client
            result = p.complete([{"role":"system","content":"Return only JSON."},
                                 {"role":"user","content":"Return JSON with count equal to 3."}],
                                {"type":"object","properties":{"count":{"type":"integer"}},
                                 "required":["count"],"additionalProperties":False})
            outcome = "PASS" if json.loads(result) == {"count":3} else "unexpected"
    except Exception as exc:
        outcome = type(exc.__cause__ or exc).__name__
    return f"{name} {status} {outcome}"


used = False
def allowed(project_id):
    return hashlib.sha256(project_id.encode()).hexdigest() == "93442135d4be8e15d2e4c71beb4d606a09d81fc83fd300f6aa1c94ae29a25c08" and time.time() < 1798258790

def run():
    global used
    if used:
        return "Already checked"
    used = True
    with ThreadPoolExecutor(max_workers=3) as pool:
        return " | ".join(pool.map(check, ("gemini", "groq", "nvidia")))
