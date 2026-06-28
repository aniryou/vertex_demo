"""The order-triage agent: Google ADK + Gemini, with a RAG policy tool and back-office tools.

Exposes `root_agent` (the ADK convention consumed by `adk run` / `adk deploy agent_engine`).
"""
from google.adk.agents import LlmAgent

from . import config
from .tools import flag_order, get_credit_status, query_orders, search_policies

INSTRUCTION = """You are an order-triage assistant for back-office analysts.
Given an order, decide whether it needs human review, and act:

1. Use `query_orders` to look up the order and its customer (amount, status, risk score).
2. Use `get_credit_status` to check the customer's SAP credit.
3. Use `search_policies` to retrieve the governing policy BEFORE deciding, and cite it.
4. If the policy and facts warrant it, call `flag_order` with a concise reason.

Be concise. Always ground the decision in a retrieved policy passage."""

root_agent = LlmAgent(
    name="order_triage",
    model=config.MODEL,
    instruction=INSTRUCTION,
    tools=[query_orders, get_credit_status, search_policies, flag_order],
)
