# lib/ — `agent_kit`

The agent-agnostic **Google ADK + Vertex AI** helper toolkit. It holds the plumbing every ADK
agent in this repo reuses — the Apigee egress client, the per-request user-identity read, and
Vertex AI RAG retrieval — so a new agent is a thin consumer rather than a copy-paste of the
runtime wiring.

> **Status: built.** Consumed by [`../agent/`](../agent/).

## Design: a pure helper toolkit

`agent_kit` is a **flat set of composable helpers with zero control flow and zero configuration
decisions.** The consuming agent owns its assembly — it builds the `LlmAgent`, defines its tool
functions, and chooses its model — and calls these helpers, passing every value (gateway
base/host, RAG corpus, project/location) in as an argument. There is no app factory, agent
spec, or shared config object. This keeps the library reusable across agents and trivially
testable offline.

## What's in it

| Module | Helper | Role |
|---|---|---|
| `infra/gateway.py` | `call_apigee(path, *, base, host, jwt, …)` | The single governed egress: forward the user JWT to Apigee; Apigee picks the egress identity (OBO for Snowflake, gateway identity for the rest). Returns parsed JSON or `{"_error", "detail"}`. |
| `infra/identity.py` | `user_jwt(tool_context)` | The signed-in user's JWT read from ADK session state (`state["user_jwt"]`); raises `PermissionError` when absent (fail closed). |
| `knowledge/rag.py` | `rag_retrieve(query, *, corpus, project, location, …)` | Vertex AI RAG Engine retrieval → `{"passages": [{"source", "text"}]}`. A direct Vertex call; RAG is not a governed backend. |

## How an agent consumes it

```python
import agent_kit as kit

# a backend tool — the per-agent surface; transport comes from the kit
def get_credit_status(customer_id: str, tool_context) -> dict:
    """Get SAP credit status for a customer. Args: customer_id: e.g. "C-001"."""
    return kit.call_apigee(
        f"/sap/credit-status/{customer_id}",
        base=config.APIGEE_BASE, host=config.APIGEE_HOST,
        jwt=kit.user_jwt(tool_context), skip_tls_verify=config.APIGEE_SKIP_TLS_VERIFY,
    )

# a RAG tool — ADK derives the schema from this wrapper's signature + docstring
def search_policies(query: str) -> dict:
    """Retrieve governing policy passages. Args: query: the policy question."""
    return kit.rag_retrieve(query, corpus=config.RAG_CORPUS,
                            project=config.PROJECT, location=config.LOCATION)
```

## Packaging

`agent_kit` is consumed two ways:

- **Local dev / tests:** the agent depends on it via a uv path source
  (`agent-kit = { path = "../lib", editable = true }` in `../agent/pyproject.toml`).
- **Agent Engine deploy:** the agent's deploy script ships both `order_triage` and `agent_kit`
  as `extra_packages`, and `agent_kit`'s only third-party dependency
  (`google-cloud-aiplatform`, for `vertexai.rag`) is already in the agent's `requirements.txt`.

## Lazy imports

`import agent_kit` succeeds with only the standard library. `vertexai` is imported lazily inside
the RAG helpers, so importing the package — and running the hermetic test suite — needs no GCP
SDK and no network.
