# CLAUDE.md — stubs/

Three FastAPI tool services on Cloud Run (private, behind Apigee). See [`README.md`](README.md) and
the root [`../CLAUDE.md`](../CLAUDE.md).

> **Status: built.** See [`../docs/build-plan.md`](../docs/build-plan.md) M3.

## Operating notes

- **Cloud Run, not Lambda:** delete the mangum/`lambda_handler` adapter; entrypoint is
  `uvicorn app:app --port $PORT`. Build `linux/amd64` (Cloud Run does **not** run arm64).
- **`google-cloud-*` SDKs are NOT runtime-provided** — package them. Keep lazy-import-at-call-site
  for test hermeticity (FastAPI `TestClient` tests must not need cloud creds).
- **Internal ingress only.** The stub never validates the *agent* — Apigee is the gate. The
  **Snowflake** stub still enforces **"no bearer ⇒ 401"** (RLS is meaningless without a real user) and
  forwards the OBO bearer to Snowflake; it holds no Snowflake login secret of its own.
- **SAP / order-actions** receive the gateway's identity (Apigee `<GoogleIDToken>`); they enforce
  business logic only (no per-user RBAC) — matches bedrock-demo.
- The committed `openapi.json` per service is the Apigee proxy spec — keep it the single contract.
