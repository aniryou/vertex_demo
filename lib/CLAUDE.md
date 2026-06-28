# CLAUDE.md — lib/

Working brief for **agent_kit** — the agent-agnostic **Google ADK + Vertex AI helper toolkit**
(src layout: `src/agent_kit/`). It is a flat set of composable helpers every ADK agent in this
repo can reuse. The library has **zero control flow and makes zero configuration decisions**:
the consuming agent owns assembly (it builds its `LlmAgent`, owns its tool surface, and chooses
its model) and calls these `kit.*` helpers, passing every value in as an argument. There is **no
app factory, agent spec, or shared config object** here. See [`README.md`](README.md) for the
one-paragraph overview and the root [`../CLAUDE.md`](../CLAUDE.md) for cross-folder invariants.

## Commands

Python is pinned to ≥3.11; everything runs through `uv`.

```bash
uv sync --extra dev                # venv + dev deps (pytest, ruff)
uv run pytest tests -q             # hermetic unit tests — no network, no GCP
uv run ruff check .                # lint (line-length 100; select E,F,I,UP,B; E501 ignored)
```

## Public API

A flat set of helpers re-exported from the package root (`import agent_kit as kit`):

- **`call_apigee(path, *, base, host, jwt, method="GET", payload=None, skip_tls_verify=False, timeout=120)`**
  — the Apigee egress client. Carries only the user JWT as the bearer (Apigee picks the egress
  identity); sends `host` as the `Host` header so `base` may be a private IP. Returns the parsed
  JSON, or `{"_error", "detail"}` on an HTTP error.
- **`user_jwt(tool_context)`** (and the `identity` module) — the signed-in user's JWT read from
  ADK session state (`state["user_jwt"]`). Raises `PermissionError` when absent (fail closed).
- **`rag_retrieve(query, *, corpus, project, location, top_k=4, max_chars=1200)`** — Vertex AI
  RAG Engine retrieval; returns `{"passages": [{"source", "text"}]}`.

## Layout

- `src/agent_kit/`
  - `infra/` — `gateway.py` (`call_apigee` + the cached `_tls_context`), `identity.py`
    (`user_jwt` — the session-state OBO-bearer read).
  - `knowledge/` — `rag.py` (`rag_retrieve` + the cached `_init_vertex`).
- `tests/` — hermetic unit tests (identity read, gateway request shaping + HTTP-error handling,
  RAG passage shaping) with `vertexai`/`urlopen` stubbed; no network, no GCP.

## How it works (orientation)

- **Pure toolkit — no control flow, no config decisions.** The library exposes helpers; the
  **agent owns assembly.** The agent reads its own config (model, RAG corpus, Apigee base/host)
  and passes those values *into* these helpers. No env reads, no config object, no factory here.
- **Agent-agnostic.** Nothing under `agent_kit` may import a per-agent package or hard-code an
  agent's corpus, tool name, or gateway address.
- **Gateway is the only tool path.** `call_apigee` is the single governed egress; RAG retrieval
  is a direct Vertex call (RAG is not a governed backend, so it does not traverse Apigee).
- **ADK tool wrappers stay in the agent.** ADK derives a tool's name/description/argument schema
  from the wrapper function's signature and docstring, so each agent defines its own tool
  functions (the per-agent surface) and calls `kit.*` for the transport.

## Conventions & gotchas

- **Prefer built-ins and the existing stack over custom code** (stdlib, deps already in
  `pyproject.toml`, Vertex/ADK primitives) — hand-roll a helper or add a dependency only when
  nothing existing fits.
- **Import siblings as absolute `agent_kit.*` paths** — consistently across all modules.
- **Comments and docstrings state the code's _current_ what / why / how** — never how it got
  there. No provenance, change history, or PR/phase references inline.
- **`import agent_kit` must succeed with only the standard library.** `vertexai`
  (google-cloud-aiplatform) is lazy-imported inside the RAG helpers — never at module top level —
  so the package imports (and the tests run) without the GCP SDK.
- **Tests must stay hermetic** — no network, no GCP, no model. Stub `vertexai`/`urlopen`.
- **Keep this file lean.** Correct a stale line rather than appending a new one.

## Git / PRs

- Branch off `main`; conventional commit subjects (`feat(lib):`, `docs:`, `chore:`).
