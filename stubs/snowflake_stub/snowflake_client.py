"""Snowflake data tool — Cortex Analyst `/ask` over the `ORDERS_SV` semantic view.

Cortex Analyst turns the NL question into SQL over the semantic view; the SQL API runs it.
Both calls carry the same per-user OBO bearer (token-type `OAUTH`), so the query runs in the
user's Snowflake context and the row-access policy scopes the rows.

Config comes from **GCP Secret Manager** (`SNOWFLAKE_SECRET_NAME` = a secret resource name).
When unset, the tool runs in **canned mode** — it still requires the OBO bearer (enforced in
app.py) but returns placeholder rows, so the Cloud Run + (later) Apigee plumbing is provable
without a live Snowflake account.
"""
from __future__ import annotations

import json
import os
import urllib.request

_CANNED_ROW = {"order_id": "O-1003", "customer_id": "C-001", "amount": 85000, "status": "OPEN", "risk_score": "high"}


def _config() -> dict | None:
    name = os.environ.get("SNOWFLAKE_SECRET_NAME")
    if not name:
        return None  # canned mode
    from google.cloud import secretmanager  # lazy: only needed when wired to a real Snowflake

    client = secretmanager.SecretManagerServiceClient()
    payload = client.access_secret_version(name=name).payload.data.decode()
    return json.loads(payload)


def _post(host: str, path: str, body: dict, oauth_token: str) -> dict:
    """One Snowflake REST POST as the signed-in user (token-type OAUTH)."""
    req = urllib.request.Request(
        f"https://{host}{path}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {oauth_token}",
            "X-Snowflake-Authorization-Token-Type": "OAUTH",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=65) as r:
        return json.load(r)


def ask(question: str, oauth_token: str) -> dict:
    """Answer an NL question. Returns `{question, sql, rows, row_count, explanation}`.

    `oauth_token` is the per-user OBO bearer; it is forwarded to Snowflake so RLS scopes
    the rows. In canned mode it is accepted (the 401 gate already ran) but not used upstream.
    """
    cfg = _config()
    if cfg is None:
        return {
            "question": question,
            "sql": None,
            "rows": [_CANNED_ROW],
            "row_count": 1,
            "explanation": "canned mode (no SNOWFLAKE_SECRET_NAME); OBO bearer received and would "
            "be forwarded to Cortex Analyst + SQL API as token-type OAUTH.",
            "_stub": True,
        }

    host = cfg["host"]
    view = cfg.get("semantic_view") or f"{cfg['database']}.{cfg['schema']}.ORDERS_SV"
    reply = _post(
        host,
        "/api/v2/cortex/analyst/message",
        {"semantic_view": view, "messages": [{"role": "user", "content": [{"type": "text", "text": question}]}], "stream": False},
        oauth_token,
    )
    content = (reply.get("message") or {}).get("content", [])
    sql = next((p.get("statement") for p in content if p.get("type") == "sql"), None)
    explanation = " ".join(p["text"] for p in content if p.get("type") == "text" and p.get("text")).strip()

    rows: list[dict] = []
    if sql:
        d = _post(
            host,
            "/api/v2/statements",
            {"statement": sql, "timeout": 60, "warehouse": cfg["warehouse"], "database": cfg["database"], "schema": cfg["schema"]},
            oauth_token,
        )
        cols = [c["name"].lower() for c in d.get("resultSetMetaData", {}).get("rowType", [])]
        rows = [dict(zip(cols, row, strict=False)) for row in d.get("data", [])]

    return {"question": question, "sql": sql, "rows": rows, "row_count": len(rows), "explanation": explanation}
