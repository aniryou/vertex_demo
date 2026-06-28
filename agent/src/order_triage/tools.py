"""Agent tools.

`search_policies` retrieves from the live RAG Engine corpus (a direct Vertex call — RAG is
not a governed backend, so it does not go through Apigee).

The other three are **backend tools routed through Apigee**, the single governed egress
gateway. Each forwards the signed-in user's Entra JWT — read from session state, never from
the model — as the bearer; Apigee runs OBO for Snowflake (per-user RLS) and swaps in the
gateway identity (`<GoogleIDToken>`) for SAP / order-actions. The agent holds no token code.

Apigee is the PSC-only eval runtime; the deployed Agent Engine reaches it over its PSC
interface (network attachment in `vd-net`) at a private IP, addressed with the envgroup Host
header. The eval cert is self-signed, so TLS verification is skipped (eval only). See `infra/apigee/`.

All tools are plain functions (ADK auto-wraps them as FunctionTools — no `@tool` decorator).
The `tool_context: ToolContext` parameter is injected by ADK and is not exposed to the model.
NOTE: `search_policies` wraps `rag.retrieval_query` rather than ADK's native
`VertexAiRagRetrieval`, because Vertex Gemini rejects mixing a native retrieval tool with
function tools in one request (400 INVALID_ARGUMENT).
"""
import functools
import json
import ssl
import urllib.error
import urllib.request

import vertexai
from google.adk.tools import ToolContext
from vertexai import rag

from . import config

_TLS = ssl.create_default_context()
if config.APIGEE_SKIP_TLS_VERIFY:  # eval Apigee uses a self-signed cert reached by private IP
    _TLS.check_hostname = False
    _TLS.verify_mode = ssl.CERT_NONE


@functools.lru_cache(maxsize=1)
def _init_vertex() -> bool:
    vertexai.init(project=config.PROJECT, location=config.LOCATION)
    return True


def _user_jwt(tool_context: ToolContext) -> str:
    """The signed-in user's Entra JWT, seeded into session state by the caller (the app)."""
    jwt = (tool_context.state or {}).get("user_jwt") if tool_context else None
    if not jwt:
        raise PermissionError("no user_jwt in session state — the caller must forward the Entra user token")
    return jwt


def _apigee(tool_context: ToolContext, path: str, method: str = "GET", payload: dict | None = None) -> dict:
    """Call a backend through Apigee, carrying only the user JWT (Apigee picks the egress identity)."""
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Host": config.APIGEE_HOST, "Authorization": f"Bearer {_user_jwt(tool_context)}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{config.APIGEE_BASE}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120, context=_TLS) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_error": e.code, "detail": e.read().decode()[:400]}


def search_policies(query: str) -> dict:
    """Retrieve governing policy passages (order-review / credit / dispute) from the knowledge base.

    Args:
        query: the policy question to look up, e.g. "when must a high-value order get human review".
    """
    _init_vertex()
    res = rag.retrieval_query(
        text=query,
        rag_resources=[rag.RagResource(rag_corpus=config.RAG_CORPUS)],
        rag_retrieval_config=rag.RagRetrievalConfig(top_k=4),
    )
    return {
        "passages": [
            {"source": getattr(c, "source_uri", ""), "text": (c.text or "").strip()[:1200]}
            for c in res.contexts.contexts
        ]
    }


def query_orders(question: str, tool_context: ToolContext) -> dict:
    """Query orders and customers from the data warehouse in natural language.

    Runs as the signed-in user via Apigee OBO → Snowflake + Cortex Analyst, so per-user RLS
    decides which rows are visible.

    Args:
        question: a natural-language question about orders or customers.
    """
    return _apigee(tool_context, "/snowflake/ask", "POST", {"question": question})


def get_credit_status(customer_id: str, tool_context: ToolContext) -> dict:
    """Get SAP credit status for a customer.

    Called on the gateway identity (no per-user RBAC) via Apigee → SAP credit stub.

    Args:
        customer_id: the customer id, e.g. "C-001".
    """
    return _apigee(tool_context, f"/sap/credit-status/{customer_id}")


def flag_order(order_id: str, reason: str, tool_context: ToolContext) -> dict:
    """Flag an OPEN order for human review.

    Called on the gateway identity via Apigee → order-actions stub (which enforces OPEN-only).

    Args:
        order_id: the order id to flag, e.g. "O-1003".
        reason: a concise reason for flagging.
    """
    return _apigee(tool_context, f"/order-actions/orders/{order_id}/flag", "POST", {"reason": reason})
