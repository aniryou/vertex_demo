# CLAUDE.md — agent/

Google ADK agent on Vertex AI Agent Engine. See [`README.md`](README.md) and the root
[`../CLAUDE.md`](../CLAUDE.md) for cross-folder invariants.

> **Status: built.** See [`../docs/build-plan.md`](../docs/build-plan.md) M2.

## Operating notes

- **No `@tool` decorator in ADK Python** — pass plain functions in `tools=[...]`; ADK auto-wraps as
  `FunctionTool`. Backend tools come from a fixed `OpenAPIToolset` (base URL = Apigee).
- **Zero token code.** The agent forwards the user JWT as the bearer to Apigee; Apigee brokers OBO.
  The agent process must hold no Entra/Snowflake client secret.
- **Stream classifier is re-authored** for ADK `Event` objects (Strands event shapes differ). The
  old Strands repr-sanitization can be deleted — ADK emits typed events.
- **Tracing:** enable via `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true` / `enable_tracing=True`,
  not the generic `opentelemetry-instrument` launcher. Propagate W3C `traceparent` into Apigee so the
  trace is end-to-end. `gen_ai.usage.*` is experimental — keep a custom token metric as the source of truth.
- **RAG tool:** `VertexAiRagRetrieval(similarity_top_k=..., vector_distance_threshold=...)`; env
  `RAG_CORPUS` replaces `KNOWLEDGE_BASE_ID`. Verify multi-tool co-existence (isolate on a sub-agent if needed).
- `session_id=None ⇒ stateless`. Model facts/preferences/summaries as distinct Memory Bank scopes.
- Prefer managed Vertex/ADK built-ins over custom code.
