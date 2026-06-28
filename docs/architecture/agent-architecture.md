
![Agent reasoning plane — ADK + Gemini + agent_kit](agent-architecture.svg)

This plane zooms into the **agent reasoning loop** of vertex-demo: an ADK `LlmAgent` on Vertex AI Agent Engine reasoning with Gemini 2.5 Flash-Lite, its four tools, and the shared `agent_kit` transport — showing that the agent holds **no token code** and never calls a backend directly. It omits the build/deploy and observe tributaries and the analyst sign-in; for the full lifecycle see the end-to-end view.

**Legend** — icons L→R: Microsoft Entra ID (`entra`) · Cloud Run app (`gcp_run`) · Agent Engine / Gemini / Sessions+Memory / RAG Engine (`gcp_vertex`) · Model Armor (`gcp_armor`) · `agent_kit` library (`python`) · Cloud Storage (`gcp_gcs`) · Apigee X (`gcp_apigee`) · VPC vd-net (`gcp_vpc`) · Cloud Run backends (`gcp_run`) · Snowflake (`snowflake`). Edge kinds: **req** (thick dark = request/data) · **id** (blue dashed = identity/token) · **sup** (thin grey = supporting/telemetry).

## How to read it

The numbered **req** spine is the live reasoning path; `a/b` mark the egress fan-out at Apigee.

1. **stream + JWT** — the Cloud Run app streams the analyst's turn into Agent Engine and seeds the signed-in user's JWT into ADK session state (`state["user_jwt"]`). The Entra **id** edge (blue dashed, top-left) is the origin of that token; Agent Engine forwards it but decodes it only for the memory-partition key, never for authorization.
2. **reason** — the ADK `LlmAgent` calls Gemini 2.5 Flash-Lite. Two **sup** edges close the reasoning sub-loop: every model turn is **screened** by Model Armor (synchronous screen-then-stream) and **recall** pulls from Agent Engine Sessions + Memory Bank (short- and long-term).
3. **search_policies** — a direct Vertex AI RAG Engine retrieval (`text-embedding-005`) over the `kb/` policy docs in Cloud Storage. RAG is **not** a governed backend, so this tool does not traverse Apigee; it returns grounding passages the agent must cite. (`ingest` is the supporting load of `kb/` into the corpus.)
4. **tool call** — the other three tools (`query_orders`, `get_credit_status`, `flag_order`) hand off to the shared **`agent_kit`** library. The agent owns only the per-tool surface (names + docstrings → the ADK schema); the transport lives in the kit.
5. **call_apigee + JWT** — `agent_kit` (`call_apigee` + `user_jwt`) forwards the session-state user JWT as the bearer to **Apigee X**, the single governed egress. Egress reachability rides the **PSC interface** (the `sup` edge up to VPC vd-net): Agent Engine reaches the PSC-only Apigee runtime over its PSC-I at the private IP.
6. Apigee runs `VerifyJWT` and brokers identity per target: **6a OBO callout** mints a per-user on-behalf-of bearer for the private Cloud Run snowflake stub, which forwards it (`OAUTH bearer`) to Snowflake where Cortex Analyst + per-user RLS decide what rows are visible; **6b GoogleIDToken** swaps in the gateway's own identity for the SAP/order-actions stub (no per-user RBAC). Both backends are private, PSC-only — the gateway cannot be bypassed.

## Provenance

| Box / edge | Real vertex-demo source |
|---|---|
| Agent Engine · ADK `LlmAgent` | `agent/src/order_triage/agent.py` (`root_agent = LlmAgent(...)`); `agent/CLAUDE.md`; `docs/architecture.md` §Agent runtime |
| Gemini 2.5 Flash-Lite | `agent/src/order_triage/config.py` (`MODEL`); `docs/architecture.md` §Model |
| Model Armor (screen) | `docs/architecture.md` §Guardrails (synchronous screen-then-stream) |
| Sessions + Memory Bank (recall) | `docs/architecture.md` §Memory (`VertexAiSessionService` / `VertexAiMemoryBankService`) |
| `search_policies` → RAG Engine | `agent/src/order_triage/tools.py:search_policies`; `kit.rag_retrieve`; `lib/README.md` (`knowledge/rag.py`); `docs/architecture.md` §Knowledge/RAG |
| `agent_kit` (`call_apigee` · `user_jwt` · `rag`) | `lib/README.md`, `lib/CLAUDE.md`, `lib/src/agent_kit/{infra/gateway.py,infra/identity.py,knowledge/rag.py}`; consumed via `tools.py:_apigee` |
| `query_orders` / `get_credit_status` / `flag_order` → Apigee | `agent/src/order_triage/tools.py` (each calls `kit.call_apigee` with `kit.user_jwt`); `config.py` (`APIGEE_BASE/HOST`) |
| Apigee X · VerifyJWT · OBO callout · GoogleIDToken | `infra/apigee/README.md` (`vd-snowflake-obo`, `vd-sap-gw`, `vd-orders-gw`); `docs/decisions.md` D3–D5; `docs/adr/0001-managed-obo-and-central-governance.md` |
| VPC vd-net · Agent Engine PSC-I | `agent/src/order_triage/config.py` (private IP + envgroup Host); `docs/build-plan.md` M4 (`vd-ae-subnet`, `vd-ae-psc-na`, `psc_interface_config`) |
| Cloud Run backends (private, PSC-only) | `docs/architecture.md` §Tool backends; `infra/apigee/README.md` |
| Snowflake · Cortex Analyst · RLS | `docs/architecture.md` §Data backend; `docs/decisions.md` D2 |
| user JWT (Entra) | `docs/architecture.md` §Identity & OBO; `docs/decisions.md` D3 |
