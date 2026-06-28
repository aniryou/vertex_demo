"""Apigee egress client — the single governed tool transport.

Every backend tool call is routed through Apigee, the one governed egress gateway: the caller
forwards the signed-in user's JWT as the bearer and mints nothing itself; Apigee runs the
on-behalf-of exchange for the per-user backend (Snowflake) and swaps in the gateway identity
for the rest (SAP, order-actions). The backends are private (PSC-only), so this is the only
path to them.

`call_apigee` takes the gateway base/host and TLS posture as explicit arguments — no global
config — so any agent can reuse it. The evaluation Apigee runtime is reached at a private IP
with a self-signed certificate, so `skip_tls_verify` disables verification on that path only.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from functools import lru_cache


@lru_cache(maxsize=2)
def _tls_context(skip_verify: bool) -> ssl.SSLContext:
    """A TLS context, cached by posture. `skip_verify` is for the private-IP eval runtime only."""
    ctx = ssl.create_default_context()
    if skip_verify:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def call_apigee(
    path: str,
    *,
    base: str,
    host: str,
    jwt: str,
    method: str = "GET",
    payload: dict | None = None,
    skip_tls_verify: bool = False,
    timeout: int = 120,
) -> dict:
    """Call a backend through Apigee, carrying only the user JWT (Apigee picks the egress
    identity). `host` is sent as the `Host` header (the envgroup hostname), so `base` may be a
    private IP. Returns the parsed JSON body, or `{"_error", "detail"}` on an HTTP error."""
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Host": host, "Authorization": f"Bearer {jwt}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{base}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_tls_context(skip_tls_verify)) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_error": e.code, "detail": e.read().decode()[:400]}
