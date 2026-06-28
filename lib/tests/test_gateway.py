"""Hermetic tests for the Apigee egress client (no network — urlopen is stubbed)."""

from __future__ import annotations

import io
import json
import ssl
import urllib.error
import urllib.request

from agent_kit.infra import gateway
from agent_kit.infra.gateway import _tls_context, call_apigee


class _FakeResp:
    def __init__(self, body: bytes):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def test_get_request_shape_and_parse(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=None, context=None):
        seen["req"] = req
        seen["timeout"] = timeout
        seen["context"] = context
        return _FakeResp(json.dumps({"ok": True, "rows": 12}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    out = call_apigee(
        "/sap/credit-status/C-001",
        base="https://10.10.0.2",
        host="example.host",
        jwt="tok-abc",
    )

    req = seen["req"]
    assert out == {"ok": True, "rows": 12}
    assert req.full_url == "https://10.10.0.2/sap/credit-status/C-001"
    assert req.get_method() == "GET"
    assert req.data is None
    # urllib title-cases header keys.
    assert req.headers["Authorization"] == "Bearer tok-abc"
    assert req.headers["Host"] == "example.host"
    assert "Content-type" not in req.headers  # no body ⇒ no content-type


def test_post_sends_json_body(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=None, context=None):
        seen["req"] = req
        return _FakeResp(b"{}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    call_apigee(
        "/snowflake/ask",
        base="https://gw",
        host="h",
        jwt="t",
        method="POST",
        payload={"question": "how many orders?"},
    )

    req = seen["req"]
    assert req.get_method() == "POST"
    assert json.loads(req.data) == {"question": "how many orders?"}
    assert req.headers["Content-type"] == "application/json"


def test_http_error_is_returned_not_raised(monkeypatch):
    def fake_urlopen(req, timeout=None, context=None):
        raise urllib.error.HTTPError(
            url=req.full_url, code=403, msg="Forbidden", hdrs=None, fp=io.BytesIO(b"no token")
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    out = call_apigee("/sap/x", base="https://gw", host="h", jwt="t")
    assert out["_error"] == 403
    assert out["detail"] == "no token"


def test_skip_tls_verify_disables_verification():
    gateway._tls_context.cache_clear()
    ctx = _tls_context(True)
    assert ctx.verify_mode == ssl.CERT_NONE
    assert ctx.check_hostname is False
    # The default (verifying) posture is a distinct, cached context.
    assert _tls_context(False) is not ctx
    assert _tls_context(True) is ctx  # cached by posture
