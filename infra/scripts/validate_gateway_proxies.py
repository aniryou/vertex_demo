#!/usr/bin/env python3
"""Validate the SAP + order-actions GATEWAY-IDENTITY proxies through Apigee (on GCP).

These two proxies mirror `vd-snowflake-obo` but use the GATEWAY identity instead of OBO:
Apigee validates the Entra user JWT (coarse `VerifyJWT` gate), strips it, then calls the
IAM-gated Cloud Run stub with a Google OIDC ID token minted from the proxy service account
(`<Authentication><GoogleIDToken>`). No OBO, no per-user RBAC — matches bedrock-demo.

Path exercised: user token -> in-VPC tester -> Apigee (VerifyJWT + GoogleIDToken) -> Cloud Run stub.
The caller sends ONLY the Entra user token; Apigee swaps in the gateway identity.

    set -a; . ./.env; set +a
    uv run --with google-auth python infra/scripts/validate_gateway_proxies.py

Prints claims/results only, never tokens.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

import google.auth
from google.auth import impersonated_credentials
from google.auth.transport.requests import Request as GRequest

TOKEN_ENDPOINT = os.environ["ENTRA_TOKEN_ENDPOINT"]
TESTER_URL = os.environ.get("TESTER_URL", "")
PROXY_SA = os.environ.get("APIGEE_PROXY_SA", "")


def entra_user_token() -> str:
    """Mint an Entra USER token (ROPC, audience = agent app) for the test user."""
    form = {
        "grant_type": "password",
        "client_id": os.environ["ENTRA_AGENT_APP_ID"],
        "client_secret": os.environ["ENTRA_AGENT_CLIENT_SECRET"],
        "scope": os.environ["ENTRA_AGENT_SCOPE"],
        "username": os.environ["ENTRA_TEST_USER"],
        "password": os.environ["ENTRA_TEST_PASSWORD"],
    }
    req = urllib.request.Request(
        TOKEN_ENDPOINT,
        data=urllib.parse.urlencode(form).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req) as r:
        return json.load(r)["access_token"]


def tester_id_token() -> str:
    """Mint a Google OIDC ID token (aud = tester URL) by impersonating the proxy SA, which holds
    run.invoker on the IAM-gated tester."""
    source, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    target = impersonated_credentials.Credentials(
        source_credentials=source,
        target_principal=PROXY_SA,
        target_scopes=["https://www.googleapis.com/auth/cloud-platform"],
    )
    idc = impersonated_credentials.IDTokenCredentials(target, target_audience=TESTER_URL, include_email=True)
    idc.refresh(GRequest())
    return idc.token


def relay(id_token: str, user_token: str, path: str, method: str = "GET", body: dict | None = None) -> dict:
    payload: dict = {"user_token": user_token, "path": path, "method": method}
    if body is not None:
        payload["body"] = body
    req = urllib.request.Request(
        f"{TESTER_URL}/relay",
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {id_token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=130) as r:
        return json.load(r)


def main() -> None:
    user = entra_user_token()
    idt = tester_id_token()
    print("SAP  GET /sap/credit-status/C-002 (on_hold) ->",
          relay(idt, user, "/sap/credit-status/C-002"))
    print("SAP  GET /sap/credit-status/C-001 (ok)      ->",
          relay(idt, user, "/sap/credit-status/C-001"))
    print("ORD  POST /order-actions/orders/O-1003/flag (OPEN -> flagged) ->",
          relay(idt, user, "/order-actions/orders/O-1003/flag", "POST", {"reason": "credit hold + high value"}))
    print("ORD  POST /order-actions/orders/O-1001/flag (SHIPPED -> refuse) ->",
          relay(idt, user, "/order-actions/orders/O-1001/flag", "POST", {"reason": "test"}))
    # Coarse gate: an invalid/forged user JWT must hard-401 at Apigee VerifyJWT (never reach a backend).
    print("GATE GET /sap/credit-status/C-001 with a forged token (expect 401) ->",
          {"status": relay(idt, "not.a.valid.jwt", "/sap/credit-status/C-001").get("status")})


if __name__ == "__main__":
    main()
