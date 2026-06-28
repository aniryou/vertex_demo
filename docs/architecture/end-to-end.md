# End-to-end lifecycle — vertex-demo order-triage on Google Cloud

![End-to-end lifecycle — vertex-demo order-triage on Google Cloud](end-to-end-architecture.svg)


The whole system in one frame: a **live request spine (R1–R7)** down the middle, a **build/deploy tributary (B1–B5)** above it, and an **observe tributary** below. An analyst triages an order; the agent reads orders from Snowflake on the signed-in user's behalf, checks SAP credit, retrieves the governing policy, and flags risky orders — with every tool call leaving through one Apigee X gateway. **Snowflake** and **Microsoft Entra ID** sit outside the Google Cloud boundary (the one non-GCP data dependency and the external IdP).

**Legend** — icons L→R: `user` Analyst · `gcp_run` Cloud Run (the app + the three private stubs) · `gcp_vertex` Vertex AI (Agent Engine, Gemini, Sessions+Memory, RAG Engine, Gen AI Eval) · `gcp_armor` Model Armor · `gcp_apigee` Apigee X · `gcp_secrets` Secret Manager · `gcp_gcr` Artifact Registry · `gcp_gcs` Cloud Storage · `gcp_bigquery` BigQuery · `gcp_monitoring` Cloud Trace/Monitoring · `github` / `ghactions` / `terraform` build chain · `entra` Microsoft Entra ID · `snowflake` Snowflake. Edge kinds: **req** (thick dark = request/data) · **id** (blue dashed = identity/token/secret) · **sup** (thin grey = supporting/telemetry).

## How to read it

Follow the middle spine first; the two tributaries feed and observe it.

**Live request (R1–R7):**
1. **R1 sign-in** (id) — the user authenticates to **Microsoft Entra ID**; the **Cloud Run app** holds the Entra session.
2. **R2 triage** — the analyst asks the app to triage an order.
3. **R3 stream + JWT** — the app streams from **Agent Engine** and forwards the inbound Entra user JWT; the agent holds no token code.
4. **R4 reason** — Agent Engine's ADK loop calls **Gemini 2.5 Flash-Lite**; **Model Armor** screens the model path (prompt-injection/jailbreak), and **Sessions + Memory** supplies recall.
5. **R5 search_policies** (req) — a **direct** Vertex AI RAG Engine retrieval (not through Apigee); RAG is not a governed backend. Policy docs are ingested from **Cloud Storage** (`kb/`).
6. **R6 tool call** — every backend tool call leaves through **Apigee X**, the single governed egress gateway (`VerifyJWT` on the Entra user JWT).
7. **R7a / R7b** — Apigee fans out by target identity:
   - **R7a OBO callout** — `ServiceCallout` runs the Entra on-behalf-of exchange, injects a Snowflake-audienced bearer, and calls the private **Cloud Run snowflake** stub, which forwards it (`OAUTH bearer`) to **Snowflake** → Cortex Analyst → per-user **RLS**.
   - **R7b GoogleIDToken** — Apigee mints a Google ID token as the proxy service account (audience = the Cloud Run URL) and calls the IAM-gated **Cloud Run SAP+orders** stub on the gateway's own identity (no per-user RBAC).

   The Entra middle-tier **client secret** (id) is read from **Secret Manager** / Apigee KVM. Backends are private (internal ingress, PSC-only), so Apigee is the only door.

**Build & deploy (B1–B5):** **B1 push** to the **GitHub mono-repo** (carrying `agent_kit` + knowledge) → **B2 plan** in **GitHub Actions** (path-filtered, keyless via WIF) → **B3 build img** through **Terraform** + Cloud Build into **Artifact Registry** (amd64). Two post-apply steps branch off Terraform: **B4 deploy PSC-I** stands up the Agent Engine over its PSC interface, and **B5 import proxies** loads the Apigee proxy bundles.

**Observe (telemetry, supporting edges):** Apigee emits a **traceparent** into **Cloud Trace** (one end-to-end trace: ADK `gen_ai` spans → Apigee → backend), **metrics** into **Cloud Monitoring** (token metric, SLOs), and **analytics** into **BigQuery** (Apigee analytics + request-response logging). The loop-back closes the lifecycle: **Gen AI Eval** writes **scores → kb** back into Cloud Storage to improve the knowledge base.

## Provenance

| Box | What it is in vertex-demo | Source |
|---|---|---|
| Analyst → Cloud Run app | M5 FastAPI Entra sign-in driver | `app/`; `docs/build-plan.md` (M5) |
| Agent Engine / Gemini / Model Armor | ADK `LlmAgent` on Vertex AI Agent Engine, Gemini 2.5 Flash-Lite, Model Armor screen | `agent/src/order_triage/agent.py`, `config.py`; `docs/architecture.md` (Agent runtime, Model, Guardrails); `decisions.md` D1 |
| Sessions + Memory | Agent Engine Sessions + Memory Bank | `docs/architecture.md` (Memory) |
| Apigee X | single governed egress gateway; `VerifyJWT`, OBO `ServiceCallout`, `<GoogleIDToken>` | `infra/apigee/README.md`; `decisions.md` D4/D5; `adr/0001` |
| R7a OBO → snowflake stub → Snowflake | per-user Entra on-behalf-of → Cloud Run snowflake stub → Cortex Analyst → RLS | `infra/apigee/README.md` (`vd-snowflake-obo`); `agent/src/order_triage/tools.py:query_orders`; `decisions.md` D2/D3 |
| R7b GoogleIDToken → SAP+orders stub | gateway identity via proxy SA → IAM-gated Cloud Run stubs | `infra/apigee/README.md` (`vd-sap-gw`, `vd-orders-gw`); `tools.py:get_credit_status`/`flag_order`; `decisions.md` D5 |
| RAG Engine ⇄ Cloud Storage | direct Vertex AI RAG Engine retrieval; `kb/` docs ingested from GCS | `lib/README.md` (`rag_retrieve`); `tools.py:search_policies`; `docs/architecture.md` (Knowledge/RAG) |
| Secret Manager | Entra middle-tier client secret / Apigee KVM (out of TF state) | `infra/apigee/README.md`; `decisions.md` D3 |
| GitHub → Actions → Terraform → Artifact Registry | mono-repo, path-filtered CI via WIF, GCS-backend Terraform, amd64 images | `docs/architecture.md` (Infrastructure, CI/CD, Packaging); root `CLAUDE.md`; `infra/CLAUDE.md` |
| Cloud Trace / Monitoring / BigQuery / Gen AI Eval | traceparent trace, token metric/SLOs, analytics + request-response logging, scheduled evals | `docs/architecture.md` (Observability + evals); `decisions.md` D4; `docs/build-plan.md` (M6) |
| Microsoft Entra ID / Snowflake | external IdP+OBO and the warehouse — the two boxes outside Google Cloud | `decisions.md` D2/D3; `docs/architecture.md` (Identity & OBO, Data backend) |
