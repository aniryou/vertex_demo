# CLAUDE.md — agent/

Google ADK agent on Vertex AI Agent Engine — a **thin consumer of `agent_kit`** (`../lib`). It
**owns its assembly** (the `LlmAgent`, the tool surface, and all config) and calls `kit.*` helpers
for the agent-agnostic plumbing (Apigee egress, the session-state JWT read, RAG retrieval). See
[`README.md`](README.md), [`../lib/README.md`](../lib/README.md), and the root
[`../CLAUDE.md`](../CLAUDE.md) for cross-folder invariants.

> **Status: built.** See [`../docs/build-plan.md`](../docs/build-plan.md) M2.

## Operating notes

- **Composes `agent_kit`.** The transport — `kit.call_apigee`, `kit.user_jwt`, `kit.rag_retrieve` —
  lives in `../lib`. The functions in `tools.py` are the **per-agent surface**: their names +
  docstrings drive the ADK function-calling schema, and they read `config` to pass values into the
  helpers. Configuration decisions stay here; the lib makes none.
- **Deploy ships the lib.** Agent Engine has no editable path install, so
  `scripts/deploy_agent_engine.py` stages both `order_triage` and `agent_kit` as `extra_packages`;
  `agent_kit`'s only third-party dep (`google-cloud-aiplatform`) is already in `requirements.txt`.
- **No `@tool` decorator in ADK Python** — pass plain functions in `tools=[...]`; ADK auto-wraps as
  `FunctionTool`. Backend tools come from a fixed `OpenAPIToolset` (base URL = Apigee).
- **Zero token code.** The agent forwards the user JWT as the bearer to Apigee; Apigee brokers OBO.
  The agent process must hold no Entra/Snowflake client secret.
- **The stream classifier consumes ADK `Event` objects** — ADK emits typed events, so no
  repr-sanitization of stream output is needed.
- **Tracing:** enable via `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true` / `enable_tracing=True`,
  not the generic `opentelemetry-instrument` launcher. Propagate W3C `traceparent` into Apigee so the
  trace is end-to-end. `gen_ai.usage.*` is experimental — keep a custom token metric as the source of truth.
- **RAG tool:** `VertexAiRagRetrieval(similarity_top_k=..., vector_distance_threshold=...)`; env
  `RAG_CORPUS` replaces `KNOWLEDGE_BASE_ID`. Verify multi-tool co-existence (isolate on a sub-agent if needed).
- `session_id=None ⇒ stateless`. Model facts/preferences/summaries as distinct Memory Bank scopes.
- Prefer managed Vertex/ADK built-ins over custom code.
