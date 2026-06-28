# vertex-demo — Architecture

A reference for what each part of the system is and how it works. The *why* behind the
load-bearing choices is in [`decisions.md`](decisions.md) and [`adr/`](adr/); the build sequence is
in [`build-plan.md`](build-plan.md). This document is self-contained. Visual diagrams of every plane
live in [`architecture/`](architecture/) — start with the
[end-to-end lifecycle](architecture/end-to-end.md).

## Overview

`vertex-demo` is an order-triage agent: an analyst asks it to triage an order, and it reads
orders/customers from Snowflake, checks SAP credit, retrieves the relevant policy from a knowledge
base, and flags risky orders. Every back-office call is made **on behalf of the signed-in user**,
and the system of record (Snowflake) enforces what each user may see via row-level security.

The runtime is a **Google ADK** agent on **Vertex AI Agent Engine** (Gemini 2.5 Flash-Lite). Tool
backends are **private Cloud Run** services. Every tool call leaves the agent through **one Apigee X
proxy plane**, which brokers identity per target — a per-user on-behalf-of token for Snowflake, the
gateway's own identity for SAP/order-actions — and is the single point for governance and
telemetry. The end-to-end flow:

```
analyst → app (Entra sign-in) → Agent Engine (ADK + Gemini)
            │  forwards the user JWT, holds no token code
            ▼
        Apigee X  ── VerifyJWT ──┬── Snowflake: ServiceCallout OBO → Cloud Run stub → Cortex Analyst → Snowflake RLS
                                 └── SAP / order-actions: <GoogleIDToken> (proxy SA) → Cloud Run stub
```

Knowledge (skills + compiled ontology) is **baked into the agent** at build time; policy documents
are ingested into a managed RAG corpus and retrieved at runtime.

## Repository shape

Five folders form a pipeline; each is a stage that hands off to the next. A sixth folder, `lib/`,
is a shared toolkit the agent consumes (not a pipeline stage).

| Folder | Role | Stack |
|---|---|---|
| `knowledge/` | Ontology + skills + KB policy docs; the authoring + validation gate | Cloud Storage + Vertex AI RAG Engine; pure-Python `pyyaml`/`jsonschema` build |
| `lib/` | `agent_kit` — the agent-agnostic plumbing the agent reuses (Apigee egress client, session-state JWT read, RAG retrieval) | Python toolkit; pure helpers, no control flow or config; `google-cloud-aiplatform` (lazy) |
| `agent/` | The reasoning loop, tools, memory, guardrail, runtime entrypoint (a thin `agent_kit` consumer) | Google ADK on Vertex AI Agent Engine; Gemini 2.5 Flash-Lite; Memory Bank + Sessions; Model Armor |
| `stubs/` | SAP / order-actions / Snowflake tool backends | Cloud Run (FastAPI under `uvicorn`); Secret Manager |
| `infra/` | Terraform core + the Apigee egress gateway + provisioning scripts | `hashicorp/google` + `google-beta`, GCS backend, WIF for CI; Apigee X |
| `app/` | The demo driver: signs the user in and streams from the agent | Cloud Run + Artifact Registry + Cloud Build |

## Component architecture

### Agent runtime — ADK + Agent Engine

The agent is a Google **ADK** `LlmAgent` (`FunctionTool` / `OpenAPIToolset` + `Runner.run_async`),
deployed to **Vertex AI Agent Engine**, the managed runtime. Agent Engine deploys from Python source
(the Dockerfile is optional) and makes Sessions, Memory Bank, and tracing turnkey. It bills only
active runtime — no idle cost. Use the GA import `from vertexai import agent_engines`.

The agent-agnostic plumbing — the Apigee egress client, the session-state user-JWT read, and RAG
retrieval — lives in the shared **`lib/agent_kit`** toolkit (pure helpers, no control flow or
config). The agent owns its assembly (the `LlmAgent`, its tool functions, and all config) and calls
those helpers; the deploy ships `agent_kit` to the engine alongside the agent package.

The runtime's own principal is the **agent service account**, not the end user, so there is **no
inbound user-JWT authorizer** at the runtime. The user JWT is instead validated where it is consumed
— at Apigee, on egress (see [Identity & OBO](#identity--obo)).

### Model — Gemini 2.5 Flash-Lite

The default model is **Gemini 2.5 Flash-Lite** (~$0.10/$0.40 per 1M tokens, 1M-token context) — the
cheap, fast tier for the triage/classification loop. Step up to Gemini Flash/Pro for harder
reasoning. Bind by model string with `GOOGLE_GENAI_USE_VERTEXAI=TRUE` + project + location.

A per-request **`labels`** field (queryable in the BigQuery request-response logging table) carries
a per-invocation join key for Gemini models. Labels are format-constrained (≤63 chars,
lowercase/digits/`_`/`-`).

### Memory — Sessions + Memory Bank

Short-term state is **Agent Engine Sessions**; long-term memory is **Memory Bank** (Gemini-based
extraction + semantic retrieval), wired via ADK `VertexAiSessionService` + `VertexAiMemoryBankService`.
ADK's `PreloadMemoryTool` auto-injects relevant memories. `RetrieveMemories` exposes `top_k`
(default 3) + `similaritySearchParams`. Memory Bank scope is a free-form key-value map; model facts,
preferences, and summaries as **distinct scopes/topics**. `session_id=None` means stateless. The
Entra `sub` is used **only** as a memory-partition key — never as an authorization input.

### Knowledge / RAG — Vertex AI RAG Engine

Policy documents live in `gs://<bucket>/kb/` and are ingested into a **Vertex AI RAG Engine** managed
corpus that owns chunking, embedding, indexing, and retrieval. Operational notes verified on real
infra:

- New projects use RAG Engine **Serverless mode** in us-central1 (Spanner-backed mode is
  allowlist-only). Serverless requires no provisioning and has **no idle cost** (set via the
  v1beta1 `ragEngineConfig` PATCH: `{"ragManagedDbConfig":{"serverless":{}}}`). It is backed by
  Vector Search — enable `vectorsearch.googleapis.com`.
- The embedding model is **`text-embedding-005`** (768-dim, GA). `gemini-embedding-001` is not yet
  allowed for RAG Engine ("not allowed for use in Vertex RAG yet", observed 2026-06) — revisit.
- Ingest with `rag.import_files` from `gs://<bucket>/kb/`, which returns an LRO to poll. It has
  **no exclude filter** — `uris` support inclusion globs only, so omit non-doc files (e.g.
  `index.yaml`) with an inclusion glob (`gs://bucket/kb/**/*.md`) or object-layout discipline.
- **Retrieval tool:** the native ADK `VertexAiRagRetrieval` returns 400 when combined with function
  tools on Gemini, so the RAG tool is implemented as a **`FunctionTool` wrapping `rag.retrieval_query`**
  (`order_triage/tools.py:search_policies`); all tools then co-exist. Citations come back as
  `contexts[].text` + `source_uri` (`gs://`). The env var `RAG_CORPUS` names the corpus.
- There is **no Terraform resource for the corpus** — it is provisioned via the Python SDK/REST as a
  post-apply step (see `infra/scripts/rag_corpus.py`).

### Guardrails — Model Armor

A **Model Armor** template (prompt-injection & jailbreak detection) screens the model path: an org
baseline via floor settings plus per-request templates by id, complementing Gemini's built-in safety
filters. Model Armor is **synchronous** (screen-then-pass) — there is no async "stream while
assessing" mode, so the design is screen-then-stream. Wire it as an inline Vertex/Gemini integration,
and apply it only when fully configured.

### Tool gateway — Apigee X

**Apigee X is the single governed egress gateway.** The agent's tools point at Apigee proxies — the
agent never calls a backend directly. Backends are **private** (Cloud Run internal ingress, reachable
only via Apigee's **PSC** attachment), so the gateway cannot be bypassed. One proxy fronts each
backend, and Apigee brokers the right identity per target:

- **Snowflake** — per-user OBO (below).
- **SAP / order-actions** — the gateway's own identity: `VerifyJWT` (coarse) → `<GoogleIDToken>`
  mints a Google ID token from the **Apigee proxy service account** (audience = the Cloud Run URL) →
  the IAM-gated Cloud Run stub. No per-user RBAC — business logic only. (One-time setup: deploy each
  proxy revision with `?serviceAccount=<proxy SA>` **and** grant the Apigee service agent
  `roles/iam.serviceAccountTokenCreator` on that SA, or token minting fails with
  `GoogleTokenGenerationFailure`.)

Apigee is also the single governance and observability plane: `Quota`/`SpikeArrest` per user+tool,
threat protection, a fixed tool surface (the committed `openapi.json` per backend is the proxy
contract), Apigee Analytics with custom dimensions (tool name, `actor_id`) + BigQuery export, and
distributed tracing into **Cloud Trace** (Apigee propagates `traceparent`, so ADK `gen_ai` spans +
Apigee + backend form one end-to-end trace).

### Authorization — delegated to Snowflake RLS

There is **no separate policy engine** (no Cedar / OPA / IAM-Conditions PDP). Fine-grained per-user
**data** authorization lives entirely in **Snowflake RLS/RBAC**, the system of record. Apigee adds
only **coarse, central** guards: `VerifyJWT` (authn — invalid/missing user ⇒ 401) and the fixed tool
surface (an unregistered tool cannot be called). Per-user SAP authorization is intentionally **not**
implemented — SAP/order-actions run on the gateway identity with business-logic-only checks.

### Identity & OBO

The IdP is **Microsoft Entra ID**: Snowflake External OAuth trusts Entra (not Google), and Google has
no on-behalf-of grant that can mint a Snowflake-scoped user token — so Entra is required for the
impersonation path. The on-behalf-of exchange is a **managed Apigee policy**, not a self-hosted broker:

1. The user signs in via Entra; the `app` forwards the user token; the agent forwards it to Apigee as
   the bearer (the agent and tools hold **zero token code**).
2. Apigee `VerifyJWT` validates the Entra user JWT.
3. Apigee `ServiceCallout` runs the Entra `jwt-bearer` / `on_behalf_of` exchange
   (`assertion=<user token>`, `scope=<snowflake-resource>/session:role-any`).
4. `PopulateCache` (key = user × resource) caches the result; `AssignMessage` injects the
   Snowflake-audienced bearer.
5. The Cloud Run Snowflake stub forwards it (`X-Snowflake-Authorization-Token-Type: OAUTH`);
   Snowflake maps `upn` → user → **RLS**.

The middle-tier Entra client secret lives in an Apigee KVM / **Secret Manager**, out of Terraform
state. The rule **"no bearer ⇒ hard 401"** holds everywhere — RLS is meaningless without a real
principal.

### Data backend — Snowflake + Cortex Analyst

The warehouse is **Snowflake**. NL→SQL is **Cortex Analyst** over a `semantic_view`; per-user
**RLS** is enforced Snowflake-side, scoped by the user's OBO bearer via **Snowflake External OAuth**
(an Entra security integration mapping `upn` → Snowflake user). The per-user token must reach the
warehouse for RLS to apply — that is what the OBO seam delivers. Snowflake is the one non-GCP
dependency in an otherwise GCP-native stack (accepted).

### Tool backends — Cloud Run stubs

The three tool backends are FastAPI services on **Cloud Run** (`uvicorn`, `linux/amd64`, internal
ingress):

- **sap / order-actions** — IAM invoker check on; the only caller (Apigee) presents a Google-signed
  OIDC ID token (audience = the service URL) and holds `roles/run.invoker`.
- **snowflake** — the app validates the OBO bearer itself (`401` if missing) and forwards it to
  Snowflake; it holds no Snowflake login secret of its own. In production it is fronted by Apigee +
  internal ingress / PSC so only the gateway can reach it.

`google-cloud-*` libraries are **not** runtime-provided — they are packaged into the image. Keep the
lazy-import-at-call-site pattern so FastAPI `TestClient` tests need no cloud credentials.

### Packaging — Artifact Registry, amd64

Images are stored in **Artifact Registry** (multi-arch, on-push scanning), built by Cloud
Build/buildx. **Cloud Run requires `linux/amd64`** — an arm64-only image fails with `exec format
error`, so CI must target `--platform linux/amd64` (or a multi-arch manifest that includes amd64).
Agent Engine deploys from source and abstracts the image entirely.

### Infrastructure — Terraform (google provider)

Terraform uses the **GCS** backend (native object-generation locking) with `hashicorp/google` +
`google-beta` (+ `time`, `archive`). A separate Entra stack uses the `azuread` provider for the app
registrations. Native resources cover SLOs (`google_monitoring_slo`), dashboards, log metrics, and
alert policies.

A few agent-stack surfaces have **no Terraform resource** and are provisioned with `terraform_data`
+ `gcloud`/SDK local-exec (no drift detection): the RAG corpus, the Agent Engine deploy, the Apigee
proxy bundles, the Entra registrations, and the Snowflake `EXTERNAL_OAUTH (AZURE)` integration. Keep
`time_sleep` + `depends_on`/retry for IAM-propagation and Apigee-provisioning races.

### CI/CD — Workload Identity Federation

GitHub Actions authenticates to GCP via **Workload Identity Federation** → service-account
impersonation (`google-github-actions/auth`, CEL attribute conditions pinning repo/ref/environment),
so there are no long-lived keys. Production deploys are gated by GitHub Environments + an
environment-claim attribute condition.

### Observability + evals

- **Tracing:** Cloud Trace + Cloud Monitoring via OTel; Agent Engine built-in tracing; ADK emits
  OTel `gen_ai` spans. Enable via `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true` /
  `AdkApp(enable_tracing=True)` — **not** the generic `opentelemetry-instrument` launcher.
  `gen_ai.usage.*` token attributes are experimental (gated behind
  `OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental`) — keep a custom token metric as the
  source of truth.
- **Token metric:** emit explicitly via an OTel metrics exporter / Monitoring API (low-card labels
  like `agent_id` / `model_id`; high-card ids as log fields). Keep a "never break a turn" wrapper
  around metric emission.
- **Model-invocation logging:** Vertex request-response logging to **BigQuery** (per-endpoint).
  Embedding/summarization sub-calls under separate principals are not captured for free.
- **Dashboards / alerts / SLOs:** Cloud Monitoring dashboards + alerting policies +
  `google_monitoring_slo` + notification channels. Leaderboards via Log Analytics/BigQuery.

## Identity, secrets, registry, storage

| Concern | Binding |
|---|---|
| Auth + identity | `google-cloud-*` + ADC + per-workload service accounts; project + location set explicitly |
| Secrets | Secret Manager — container created in Terraform without a value, version injected out-of-band; native Cloud Run mount; `roles/secretmanager.secretAccessor` per secret |
| Container registry | Artifact Registry (images by digest; multi-arch; on-push scanning) |
| Object storage | Cloud Storage (`google_storage_bucket_object` for specs/docs) |
| IAM | per-workload SAs + predefined/custom roles + IAM Conditions (`roles/run.invoker`, `roles/aiplatform.user`) |

## Known limitations

Tracked, not blocking the demo:

1. **Log PII pre-write masking** — no native pre-write log-sink mask. Options: mask in the
   application, Model Armor on the model-IO path, or Pub/Sub → Dataflow → DLP → bucket.
2. **Online evaluations** — the Vertex AI Gen AI Evaluation Service has the judges
   (correctness / faithfulness / groundedness + trajectory / tool-selection) but is batch/offline.
   Reproduce "online" as a scheduled Cloud Run job that pulls sampled traces → evaluates → writes
   scores to BigQuery/Monitoring joined by `trace_id`.
3. **Render-time actor resolution** — no native server-side custom-widget. Use a Cloud Run resolver
   behind a Looker Studio community connector, or a pre-materialized `oid` → name lookup in BigQuery.

## Build order

1. **infra bootstrap:** GCS state backend, Artifact Registry, GCS buckets, WIF for CI, per-workload SAs.
2. **knowledge:** GCS `kb/` + RAG corpus (SDK) + ingest LRO; the Python build/drift gate.
3. **stubs:** Cloud Run services (amd64) + `openapi.json` per backend.
4. **agent:** ADK agent (Gemini 2.5 Flash-Lite) + Memory Bank/Sessions + Model Armor + RAG tool;
   deploy to Agent Engine.
5. **Apigee governance plane + identity:** the proxies (OBO + Google-ID-token + PSC + analytics),
   Entra registrations, and the Snowflake External OAuth integration.
6. **app:** the Cloud Run FastAPI driver streaming from the agent.
7. **observability/evals:** Cloud Trace/Monitoring/Logging wiring + SLOs + the scheduled eval pipeline.
