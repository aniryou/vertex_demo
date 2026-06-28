"""Throwaway in-VPC tester: relays a request to the PSC-only Apigee eval runtime.

Deployed on Cloud Run with Direct VPC egress into vd-net so it can reach the Apigee
PSC endpoint (10.10.0.2). Sets the envgroup Host header and skips TLS verification
(eval cert). Lets us validate the OBO proxy end-to-end from outside the VPC.
"""
import json
import os
import ssl
import urllib.request

from fastapi import FastAPI, Request

APIGEE_IP = os.environ.get("APIGEE_IP", "10.10.0.2")
APIGEE_HOST = os.environ.get("APIGEE_HOST", "YOUR_GCP_PROJECT_ID.dns-replaceme.example.com")
_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE

app = FastAPI(title="apigee-tester")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True, "apigee_ip": APIGEE_IP, "apigee_host": APIGEE_HOST}


def _call_apigee(user_token: str, path: str, method: str = "GET", payload: dict | None = None) -> dict:
    """Relay one request to the PSC-only Apigee runtime, carrying only the inbound user token."""
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Host": APIGEE_HOST, "Authorization": f"Bearer {user_token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(f"https://{APIGEE_IP}{path}", data=data, method=method.upper(), headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=120, context=_ctx) as resp:
            return {"status": resp.status, "body": json.loads(resp.read().decode())}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "error": e.read().decode()[:800]}
    except Exception as e:  # noqa: BLE001
        return {"status": -1, "error": f"{type(e).__name__}: {e}"}


@app.post("/test-snowflake")
async def test_snowflake(req: Request) -> dict:
    body = await req.json()
    user_token = body["user_token"]  # the inbound Entra USER token; Apigee does the OBO exchange
    question = body.get("question", "How many orders are there?")
    return _call_apigee(user_token, "/snowflake/ask", "POST", {"question": question})


@app.post("/relay")
async def relay(req: Request) -> dict:
    """Generic relay: POST {user_token, path, method?, body?} → Apigee. Lets us exercise the
    SAP (/sap/...) and order-actions (/order-actions/...) gateway-identity proxies too."""
    body = await req.json()
    return _call_apigee(body["user_token"], body["path"], body.get("method", "GET"), body.get("body"))
