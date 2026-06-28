"""Agent tools — the per-agent tool surface bound to this agent's backends.

`search_policies` retrieves from the live RAG Engine corpus (a direct Vertex call — RAG is not
a governed backend, so it does not traverse Apigee). The other three are backend tools routed
through Apigee, the single governed egress gateway: each forwards the signed-in user's JWT —
read from session state, never from the model — as the bearer; Apigee runs OBO for Snowflake
(per-user RLS) and swaps in the gateway identity for SAP / order-actions. The agent holds no
token code.

The transport lives in `agent_kit` (`kit.call_apigee`, `kit.user_jwt`, `kit.rag_retrieve`);
these functions are the per-agent surface — the tool names, docstrings, and the ADK-introspected
argument schema that bind that transport to this agent's backends and corpus. Configuration
(Apigee base/host/TLS, RAG corpus, project/location) is read from `config` here and passed in.

All tools are plain functions (ADK auto-wraps them as FunctionTools — no decorator). The
`tool_context: ToolContext` parameter is injected by ADK and is not exposed to the model.
NOTE: `search_policies` wraps RAG retrieval as a function tool rather than ADK's native
`VertexAiRagRetrieval`, because Vertex Gemini rejects mixing a native retrieval tool with
function tools in one request (400 INVALID_ARGUMENT).
"""
import agent_kit as kit
from google.adk.tools import ToolContext

from . import config


def _apigee(tool_context: ToolContext, path: str, method: str = "GET", payload: dict | None = None) -> dict:
    """Call a backend through Apigee, carrying only the user JWT (Apigee picks the egress identity)."""
    return kit.call_apigee(
        path,
        base=config.APIGEE_BASE,
        host=config.APIGEE_HOST,
        jwt=kit.user_jwt(tool_context),
        method=method,
        payload=payload,
        skip_tls_verify=config.APIGEE_SKIP_TLS_VERIFY,
    )


def search_policies(query: str) -> dict:
    """Retrieve governing policy passages (order-review / credit / dispute) from the knowledge base.

    Args:
        query: the policy question to look up, e.g. "when must a high-value order get human review".
    """
    return kit.rag_retrieve(
        query, corpus=config.RAG_CORPUS, project=config.PROJECT, location=config.LOCATION
    )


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
