"""End-to-end check of a running BOBI backend: create, upload, answer, confirm, read results.

Usage:  python deploy/smoke_test.py https://api.example.com [path/to/file.csv] [--token <session token>]
With sign-in turned on (ANALYST_AUTH_ISSUER set) pass a session token; without it, the
local single-user mode is used. Standard library only.
"""

import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

args = [a for a in sys.argv[1:]]
token = None
if "--token" in args:
    i = args.index("--token")
    token = args[i + 1]
    del args[i : i + 2]
base = args[0].rstrip("/") + "/api/v1"
csv = Path(args[1] if len(args) > 1 else Path(__file__).parent.parent / "backend/tests/fixtures/ecommerce_orders_messy.csv")


def call(method, path, body=None, form=None):
    headers = {"X-Review-Intent": "local-review"} if method == "POST" else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if form is not None:
        boundary = uuid.uuid4().hex
        name, content = form
        data = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: text/csv\r\n\r\n"
        ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as res:
            return json.loads(res.read() or b"null")
    except urllib.error.HTTPError as exc:
        sys.exit(f"FAIL {method} {path}: {exc.code} {exc.read().decode(errors='replace')[:300]}")


def wait_for(pid, stages, limit=300):
    end = time.time() + limit
    while time.time() < end:
        s = call("GET", f"/projects/{pid}/status")
        if s["stage"] == "failed":
            sys.exit(f"FAIL analysis: {s['error']}")
        if s["stage"] in stages:
            return s
        time.sleep(2)
    sys.exit(f"FAIL timed out waiting for {stages}")


print("health   ", call("GET", "/health"))
pid = call("POST", "/projects", {"name": "Smoke test", "business_type": "ecommerce", "goal": "Check the deploy"})["project_id"]
print("project  ", pid)
up = call("POST", f"/projects/{pid}/files", form=(csv.name, csv.read_bytes()))
print("upload   ", up.get("status"))
wait_for(pid, {"needs_answers", "ready"})
qs = call("GET", f"/projects/{pid}/questions")["questions"]
for q in qs:
    choice = q["recommended_option"] or (q["options"][0]["id"] if q["options"] else None)
    call("POST", f"/projects/{pid}/questions/{q['id']}/answer", {"option_id": choice, "apply_to_similar": False})
print("answered ", len(qs), "questions")
call("POST", f"/projects/{pid}/confirm")
wait_for(pid, {"ready"})
ins = call("GET", f"/projects/{pid}/insights")
dash = call("GET", f"/projects/{pid}/dashboard")
print("insights ", len(ins["kpis"]), "KPIs,", len(ins["findings"]), "findings")
print("dashboard", [c["title"] for c in dash["charts"]])
assert ins["kpis"] and dash["charts"], "empty results"
print("SMOKE TEST PASSED")
