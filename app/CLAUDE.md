# CLAUDE.md — app/

Thin FastAPI Entra sign-in client (the demo driver). See [`README.md`](README.md) and the root
[`../CLAUDE.md`](../CLAUDE.md).

> **Status: scaffold.** Implement per [`../docs/build-plan.md`](../docs/build-plan.md) M5.

## Operating notes

- **No agent logic, no token brokering.** The app signs the user in and forwards their Entra JWT to
  the agent; OBO happens in Apigee. The app holds only the Entra sign-in client secret (Secret Manager).
- Reads the root **`.env`** as `../.env` (Entra tenant/app, Agent Engine resource name).
- **Managed Agent Engine Sessions** replace any custom session header; delete the bedrock-demo
  event-noise parsing (ADK emits typed events).
- For multi-instance Cloud Run, use a shared session store (Firestore/Memorystore) if the app keeps
  any per-user state — prefer keeping it stateless and letting Agent Engine own sessions.
- Re-emit a stable `delta`/`step`/`done`/`error` NDJSON envelope to the browser.
