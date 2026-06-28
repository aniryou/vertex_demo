# vertex-demo — Phased Build Plan

> Sequencing for the GCP-native build. Architecture is locked in [`decisions.md`](decisions.md) +
> [`adr/0001`](adr/0001-managed-obo-and-central-governance.md). Build the **spine first**, wire the
> **Apigee governance plane** once the agent loop works, then the **two-user demo** proves OBO→RLS.

The five folders form a pipeline (`knowledge → agent → stubs → infra → app`); the milestones below
cut across them so each delivers something runnable.

## M0 — infra bootstrap (foundation)

- Enable APIs (`aiplatform`, `run`, `apigee`, `artifactregistry`, `secretmanager`, `cloudtrace`,
  `monitoring`, `bigquery`, `iam`, `sts`).
- Terraform **GCS** state backend (native locking); `hashicorp/google` + `google-beta`.
- **Artifact Registry** repo, **GCS** buckets (kb docs, artifacts), per-workload **service accounts**.
- **Workload Identity Federation** for GitHub CI (keyless).
- _Deliverable:_ `terraform apply` stands up the empty stack; CI can authenticate.

## M1 — knowledge + RAG corpus

- Author ontology/skills/KB (port from `../bedrock-demo/knowledge`); keep the pure-Python
  `pyyaml`/`jsonschema` build + drift gate.
- KB docs → `gs://<bucket>/kb/`; create a **Vertex AI RAG Engine** corpus; ingest via
  `rag.import_files` LRO (post-apply `make ingest`). Script: [`infra/scripts/rag_corpus.py`](../infra/scripts/rag_corpus.py).
- _Deliverable:_ a queryable RAG corpus + validated ontology artifacts.

**Observed on real infra (2026-06-27) — corrections to the plan:**
- New projects must use RAG Engine **Serverless mode** in us-central1 (Spanner mode is
  allowlist-only). Serverless = no provisioning, pay-per-use (set via the v1beta1
  `ragEngineConfig` PATCH: `{"ragManagedDbConfig":{"serverless":{}}}`). **No idle cost.**
- Serverless RAG is backed by **Vector Search** → enable `vectorsearch.googleapis.com`.
- **`gemini-embedding-001` is not yet allowed for RAG Engine** ("not allowed for use in
  Vertex RAG yet") → using **`text-embedding-005`** (768-dim, GA) until it is. Revisit later.
- ✅ Live corpus `ragCorpora/YOUR_RAG_CORPUS_ID`; 3 docs ingested; retrieval verified.
- _Follow-up:_ the pure-Python `pyyaml`/`jsonschema` ontology build/drift gate (content is
  ported under `knowledge/`; the validator script is still TODO).

## M2 — agent spine (deferred identity)

- **Google ADK** agent: `LlmAgent` + **Gemini 2.5 Flash-Lite** + `VertexAiRagRetrieval` +
  `VertexAiSessionService`/`VertexAiMemoryBankService` + **Model Armor** on the model path.
- Deploy to **Vertex AI Agent Engine** (`adk deploy agent_engine`).
- Use a **local/echo tool stub** to validate the reasoning loop *before* Apigee exists.
- _Deliverable:_ a deployed agent that retrieves policy and reasons — the spine works.

**Observed on real infra (2026-06-27):**
- ✅ Spine validated **locally** (`agent/scripts/run_local.py`) against live Gemini 2.5
  Flash-Lite + the RAG corpus: query_orders → get_credit_status → search_policies (live
  retrieval) → flag_order, with a policy-grounded decision. Code under `agent/`.
- **RAG tool wrapping:** the native ADK `VertexAiRagRetrieval` returns 400 when combined
  with function tools on Gemini → wrap RAG as a **FunctionTool** calling `rag.retrieval_query`
  (`order_triage/tools.py:search_policies`). All tools then co-exist.
- ✅ **Deployed to Agent Engine**. The **deployed** endpoint runs the full loop (query_orders →
  get_credit_status → live RAG search_policies → flag_order). Cost: Agent Engine bills only
  active runtime ($0.0864/vCPU-hr + $0.009/GB-hr, per-second; 50 vCPU-hr + 100 GB-hr free
  tier/month) — **no idle cost**. Live engine (PSC-I, M4): `reasoningEngines/YOUR_AGENT_ENGINE_ID`
  (the original `…/OLD_AGENT_ENGINE_ID` is superseded — no PSC). Deploy: `agent/scripts/deploy_agent_engine.py`.

## M3 — tool stubs on Cloud Run (private)

- Port the three FastAPI stubs (`sap`, `order_actions`, `snowflake`) to **Cloud Run** (uvicorn,
  no mangum, `linux/amd64`), **internal ingress**.
- Snowflake stub: forward the OBO bearer (`X-Snowflake-Authorization-Token-Type: OAUTH`), keep
  **"no bearer ⇒ 401"**; Cortex Analyst over the `semantic_view`.
- Commit `openapi.json` per backend (the Apigee proxy contract).
- _Deliverable:_ private backends, reachable only once Apigee fronts them (M4).

**Observed on real infra (2026-06-27):**
- ✅ Deployed via `stubs/deploy.sh` (one amd64 image, `APP_MODULE` selects the app):
  `vd-sap`, `vd-orders` (IAM-gated, `--no-allow-unauthenticated`), `vd-snowflake`
  (`--no-invoker-iam-check`, app-enforced OBO). URLs `https://vd-{sap,orders,snowflake}-RUNHASH-uc.a.run.app`.
- ✅ Verified: SAP `C-002`→on_hold (200) / no-token→**403**; orders O-1003 OPEN→flagged,
  O-1001 SHIPPED→refused; snowflake no-bearer→**401**, with-bearer→canned row.
- IAM (out-of-band, **codify in Terraform later**): `vd-apigee-proxy` granted `run.invoker`
  on the 3 services (the future caller); snowflake stub returns canned rows until
  `SNOWFLAKE_SECRET_NAME` (Secret Manager) is wired.
- **M3 posture is intermediate:** ingress=all + IAM. **M4 tightens to internal ingress + PSC
  behind Apigee.** `openapi.json` per backend still TODO (generate for the Apigee proxies in M4).

## M4 — Apigee governance plane + identity (the centerpiece)

- **Apigee X** + **PSC** attachment to the private Cloud Run services + proxy **service account**.
- **Snowflake proxy:** `VerifyJWT` → `ServiceCallout` (Entra `on_behalf_of`) → cache → inject bearer.
- **SAP/orders proxies:** `VerifyJWT` → `<GoogleIDToken>` (proxy SA) → Cloud Run.
- Governance: `Quota`/`SpikeArrest`, threat protection, `StatisticsCollector` (tool name, `actor_id`),
  trace config, analytics → BigQuery.
- Identity prerequisites: Entra **agent app** + **Snowflake resource/scope** registrations;
  Snowflake `EXTERNAL_OAUTH (AZURE)` integration (`upn`→user); middle-tier secret → **Secret Manager**.
- Point the agent's ADK `OpenAPIToolset` at the **Apigee** URLs; agent forwards the user JWT, no token code.
- _Deliverable:_ end-to-end OBO → Snowflake RLS through one governed plane.

**Decision + status (2026-06-27):** chosen path = **Apigee 60-day Evaluation org ($0)** (vs
pay-as-you-go ~$1,500/mo / Standard $500/mo). Apigee API enabled; eval org provisioning
**IN PROGRESS** (`organizations/YOUR_GCP_PROJECT_ID/operations/be7a15f8-…`, `disableVpcPeering:true`,
us-central1) — done, org `ACTIVE`, `billingType: EVALUATION` ($0), env `eval`.

**✅ OBO → Snowflake → RLS headline VALIDATED on real infra (2026-06-27)** using the reused AWS
Entra + Snowflake setup (`.env`), via `infra/scripts/validate_obo_snowflake.py`:
- Entra ROPC user token (aud=agent app, upn=test user) → **on-behalf-of** exchange →
  **Snowflake-scoped token** (aud=`api://YOUR_ENTRA_SNOWFLAKE_APP_ID…`, upn preserved, scp=`session:role-any`).
- Direct Snowflake (External OAuth): authenticates as `SVC_TRIAGE_TEST_ENTRA` / role
  `ORDER_TRIAGE_RO`; **RLS scopes ORDERS to 12 rows** for this user.
- Deployed **Cloud Run snowflake stub `/ask`** (configured for real Snowflake via Secret Manager
  `snowflake-config`) with the OBO bearer → **Cortex Analyst** NL→SQL → `order_count=12`
  (RLS-scoped). Full chain agent-tool → Cloud Run → Cortex Analyst → Snowflake works.
- This empirically closes the analysis's "highest-risk" gap #2 — and required **zero AWS** (Entra
  OBO + Snowflake External OAuth are cloud-agnostic).

**✅ OBO CENTRALIZED IN APIGEE — validated end-to-end (2026-06-27).** Built the governance plane on
the eval org: VPC `vd-net` + subnet + **PSC endpoint** to the Apigee `serviceAttachment` (IP
`10.10.0.2`); encrypted **KVM** `vd-entra` (client secret); proxy **`vd-snowflake-obo`**
(`VerifyJWT` → `ServiceCallout` Entra on-behalf-of → inject bearer → Cloud Run snowflake stub);
in-VPC **`vd-apigee-tester`** (Cloud Run + Direct VPC egress). Test: user token → tester → Apigee
OBO → stub → Cortex Analyst → **Snowflake RLS = 12 rows** (caller sent only the user token; Apigee
did the exchange). See [`../infra/apigee/README.md`](../infra/apigee/README.md). Created via
gcloud/REST (TODO: Terraform).

**✅ SAP + order-actions GATEWAY-IDENTITY proxies DONE + validated e2e (2026-06-27).** Built
`vd-sap-gw` (basepath `/sap`) and `vd-orders-gw` (`/order-actions`) on the eval org — same bundle as
`vd-snowflake-obo` minus the OBO ServiceCallout: `VerifyJWT-User` (coarse gate) → `AM-StripUserAuth`
→ target `<Authentication><GoogleIDToken>` (aud = Cloud Run URL) so Apigee mints a Google OIDC token
**as the proxy SA** for the IAM-gated stub. One-time setup: deploy each revision with
`?serviceAccount=vd-apigee-proxy@…` **and** grant the Apigee service agent
`roles/iam.serviceAccountTokenCreator` on that SA (without it: `GoogleTokenGenerationFailure`).
Verified via `infra/scripts/validate_gateway_proxies.py` (user token → tester `/relay` → Apigee →
stub): C-002 `on_hold`, C-001 ok, O-1003 OPEN→flagged, O-1001 SHIPPED→refused, and a **forged token
→ 401** at `VerifyJWT`. Bundles in `infra/apigee/{vd-sap-gw,vd-orders-gw}/`.

**✅ DEPLOYED AGENT → APIGEE DONE + validated e2e (2026-06-27).** The agent's three backend tools now call
Apigee at `10.10.0.2` (Host = envgroup, eval TLS skipped), forwarding the user JWT read from session state
(`tool_context.state["user_jwt"]`); `search_policies` stays direct RAG. Reachability = **Agent Engine PSC
interface (PSC-I)**: subnet `vd-ae-subnet` (10.10.1.0/28) + network attachment `vd-ae-psc-na` in `vd-net`;
engine deployed with `psc_interface_config` (vertexai SDK `package_spec`, create-time). New live engine
`reasoningEngines/YOUR_AGENT_ENGINE_ID`. Validated (`agent/scripts/test_deployed_apigee.py`): the deployed
agent → `query_orders` (OBO → Cortex Analyst → **order_count 12**, RLS) → `get_credit_status` (gateway →
SAP `C-001`) → RAG → `flag_order`. The caller seeds only the user JWT via `create_session(state=…)`.

**Remaining for M4:** governance polish (`Quota`/`SpikeArrest`/`StatisticsCollector` → BigQuery); delete the
superseded no-PSC engine `…/OLD_AGENT_ENGINE_ID`.

## M5 — app (demo driver) + the two-user test

- FastAPI **Entra sign-in** client → forwards the JWT to Agent Engine `streamQuery` → NDJSON to browser.
- **Acceptance:** User A and User B both ask "Triage order O-1003" — Snowflake RLS admits A, denies B
  on the order read; a customer/credit read (agent identity) succeeds for both; no/invalid bearer
  hard-401s at Apigee; a direct-to-Cloud-Run call is refused (PSC-only).

## M6 — observability, governance polish, CI/CD

- End-to-end **Cloud Trace** (ADK → Apigee → backend via `traceparent`); Apigee dashboards in
  **Cloud Monitoring**; token/cost custom metric; Gen AI Eval scheduled job.
- Path-filtered **GitHub Actions** + WIF; human-gated deploy (port the bedrock-demo CI shape).

## Open follow-ups (tracked, not blocking)

Log PII pre-write masking, online-eval span parenting, render-time actor resolution
(see [`aws-to-gcp-mapping.md`](aws-to-gcp-mapping.md)). Confirm region availability of Memory Bank,
Model Armor, RAG Engine, Apigee X for the target project.
