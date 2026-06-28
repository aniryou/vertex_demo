
![Memory plane — Sessions + Memory Bank](memory-architecture.svg)

Memory plane — how the order-triage agent keeps per-user state. It zooms in on the two memory stores behind the agent runtime: **Agent Engine Sessions** (short-term turn state) and **Memory Bank** (long-term, Gemini-extracted, semantically retrieved), wired through ADK's session and memory services. This is a focused zoom-in of the end-to-end hero view: it omits the live tool-call egress (Apigee, Snowflake, RAG), the build/deploy tributary, and the observe tributary — see the end-to-end plane for those.

**Legend** (icons L→R): **Microsoft Entra ID** (identity, outside the cloud) · **Analyst** (user) · **Cloud Run app** · **Agent Engine** (ADK runtime) · **VertexAiSessionService** / **VertexAiMemoryBankSvc** (ADK services) · **PreloadMemoryTool** (ADK tool) · **Agent Engine Sessions** · **Memory Bank** · **Gemini 2.5 Flash-Lite** (extraction) · **facts / preferences / summaries** scopes. Edge kinds: **req** (thick dark = request/data), **id** (blue dashed = identity claim), **sup** (thin grey = supporting mechanism).

## How to read it

The actor key arrives first: **Entra ID** issues the user's `sub` claim, which the **Cloud Run app** reads and forwards as the memory **actor** partition key (`sub claim`, the one blue identity edge). Crucially, `sub` is a *memory key only* — it is never an authorization input.

**The turn and the write path (1 → 7):**
1. **1 turn** — the analyst sends a triage turn to the app.
2. **2 run + actor** — the app invokes Agent Engine, passing the turn and the actor key.
3. **3 append events** — Agent Engine's `VertexAiSessionService` appends the turn's events to short-term state.
4. **4 persist state** — that state lands in **Agent Engine Sessions**, keyed by `session_id` (`session_id=None` ⇒ a stateless turn, nothing persists).
5. **write → 5 add closed turn** — when the turn closes, `VertexAiMemoryBankService` adds it to **Memory Bank**.
6. **6 extract** — Memory Bank invokes **Gemini** to extract durable memories from the closed turn.
7. **7a / 7b / 7c upsert** — the extracted memories are written as **distinct scopes**: `facts`, `preferences`, and `summaries`.

**The read path (8 → 9), on the next turn:**
8. **8 retrieve** — ADK's `PreloadMemoryTool` calls `RetrieveMemories` through the memory service.
9. **top_k search** (supporting) — the service runs a `top_k` semantic search (default `top_k=3`, plus `similaritySearchParams`) against Memory Bank.
10. **9 inject hits** — the relevant memories are auto-injected back into Agent Engine's prompt for the new turn.

## Provenance

| Box / edge | Backed by |
|---|---|
| Agent Engine (ADK runtime) | `agent/src/order_triage/agent.py` (`LlmAgent` `root_agent`); `agent/CLAUDE.md`; `docs/architecture.md` → *Agent runtime — ADK + Agent Engine* (D1) |
| VertexAiSessionService / VertexAiMemoryBankSvc, Sessions, Memory Bank, scopes | `docs/architecture.md` → *Memory — Sessions + Memory Bank*; `agent/CLAUDE.md` ("Model facts/preferences/summaries as distinct Memory Bank scopes"; "`session_id=None ⇒ stateless`") |
| PreloadMemoryTool / RetrieveMemories · top_k | `docs/architecture.md` → *Memory* ("ADK's `PreloadMemoryTool` auto-injects relevant memories; `RetrieveMemories` exposes `top_k` (default 3) + `similaritySearchParams`") |
| Gemini 2.5 Flash-Lite (extraction) | `agent/src/order_triage/config.py` (`MODEL=gemini-2.5-flash-lite`); `docs/architecture.md` → *Model* and *Memory* (Gemini-based extraction) |
| Entra `sub` = memory key only | `docs/decisions.md` D1/D3 ("the agent decodes `sub` as a memory key only, never for authz"); root `CLAUDE.md` invariant ("The Entra `sub` is a memory-partition key only, never an authorization input") |
| Cloud Run app (forwards sub) | `app/` (FastAPI Entra sign-in driver); `docs/build-plan.md` M5 |
