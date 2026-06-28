#!/usr/bin/env python3
"""Validate the OBO -> Snowflake -> per-user RLS path (the bedrock-demo headline, on GCP).

Reproduces, from the CLI, what Apigee will do in the deployed stack:
  1. mint a USER token for the test user (Entra ROPC, audience = agent app)
  2. exchange it on-behalf-of for a SNOWFLAKE-scoped token (Entra `jwt-bearer`)
  3. call Snowflake directly as that user (External OAuth) -> confirm identity + RLS row count
  4. call the deployed Cloud Run snowflake stub `/ask` with the OBO bearer -> Cortex Analyst, RLS-scoped

Reads config + secrets from the root `.env` (gitignored). Prints claims/results only, never tokens.
    set -a; . ./.env; set +a
    python3 infra/scripts/validate_obo_snowflake.py
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request

TOKEN_ENDPOINT = os.environ["ENTRA_TOKEN_ENDPOINT"]
SNOWFLAKE_HOST = os.environ["SNOWFLAKE_HOST"]
SNOWFLAKE_STUB_URL = os.environ.get("SNOWFLAKE_STUB_URL", "")
DB, SCHEMA, WAREHOUSE = "ORDER_TRIAGE_DB", "PUBLIC", "ORDER_TRIAGE_WH"


def _entra(form: dict) -> str:
    req = urllib.request.Request(
        TOKEN_ENDPOINT,
        data=urllib.parse.urlencode(form).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req) as r:
        return json.load(r)["access_token"]


def _claims(jwt: str) -> dict:
    p = jwt.split(".")[1]
    p += "=" * (-len(p) % 4)
    d = json.loads(base64.urlsafe_b64decode(p))
    return {k: d[k] for k in ("aud", "upn", "scp") if k in d}


def mint_obo_token() -> str:
    user = _entra({
        "grant_type": "password",
        "client_id": os.environ["ENTRA_AGENT_APP_ID"],
        "client_secret": os.environ["ENTRA_AGENT_CLIENT_SECRET"],
        "scope": os.environ["ENTRA_AGENT_SCOPE"],
        "username": os.environ["ENTRA_TEST_USER"],
        "password": os.environ["ENTRA_TEST_PASSWORD"],
    })
    print("1) user token  :", _claims(user))
    obo = _entra({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "client_id": os.environ["ENTRA_AGENT_APP_ID"],
        "client_secret": os.environ["ENTRA_AGENT_CLIENT_SECRET"],
        "assertion": user,
        "scope": os.environ["ENTRA_OBO_SCOPE"],
        "requested_token_use": "on_behalf_of",
    })
    print("2) OBO token   :", _claims(obo))
    return obo


def snowflake_sql(obo: str, statement: str) -> list:
    body = {"statement": statement, "timeout": 60, "warehouse": WAREHOUSE, "database": DB, "schema": SCHEMA}
    req = urllib.request.Request(
        f"https://{SNOWFLAKE_HOST}/api/v2/statements",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {obo}",
            "X-Snowflake-Authorization-Token-Type": "OAUTH",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=70) as r:
        return json.load(r).get("data", [])


def main() -> None:
    obo = mint_obo_token()

    ident = snowflake_sql(obo, "SELECT CURRENT_USER(), CURRENT_ROLE()")
    print("3) Snowflake identity (External OAuth):", ident)
    count = snowflake_sql(obo, f"SELECT COUNT(*) FROM {DB}.{SCHEMA}.ORDERS")
    print("   RLS-scoped ORDERS visible to this user:", count)

    req = urllib.request.Request(
        f"{SNOWFLAKE_STUB_URL}/ask",
        data=json.dumps({"question": "How many orders are there?"}).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {obo}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.load(r)
    print("4) Cloud Run stub /ask (Cortex Analyst, OBO):", {"row_count": d.get("row_count"), "rows": d.get("rows")})


if __name__ == "__main__":
    main()
