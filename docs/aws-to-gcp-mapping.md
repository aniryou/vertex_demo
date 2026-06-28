# vertex-demo — GCP-Native Re-Implementation Planning Document

> A Google Cloud native re-build of the AWS `bedrock-demo` order-triage agent. Target stack: Google ADK + Vertex AI Agent Engine (Agent Runtime), Gemini, Vertex AI RAG Engine, Model Armor, Cloud Run, BigQuery/Snowflake, Terraform (google provider). This document is self-contained — an engineer can start building from it.
>
> Source of truth: produced from a multi-agent analysis of `../bedrock-demo` (6 components, 80 individual mappings, 24 web-verified claims). The detailed per-capability table, key decisions, and open questions are in the appendices.

## 0. Naming note (Next 2026 rebrand)

At Google Cloud Next 2026 "Vertex AI" was rebranded the **Gemini Enterprise Agent Platform**; **Agent Engine** was relabeled **Agent Runtime**, and **Vertex AI Search** became **Agent Search**. The underlying APIs, SDK imports, IAM roles, and endpoints are **unchanged** (`aiplatform.googleapis.com`, `vertexai.agent_engines`, `reasoningEngines` REST resource, `roles/aiplatform.user`; RAG Engine, Vector Search, `gemini-embedding-001` keep their names). This doc uses the still-valid product names and flags the umbrella naming where it matters. **No migration is required.**

---

## 1. Strategy: keep the 5-folder pipeline, swap the bindings

The AWS repo's `knowledge -> agent -> stubs -> infra -> app` pipeline is cloud-agnostic by design (static files baked into images, env-driven config, a thin caller). We keep all five folders and re-bind each to GCP:

| Folder | Role (unchanged) | GCP stack |
|---|---|---|
| **knowledge** | Policy/KB corpus + ontology/skills authoring + build/validation gate | Cloud Storage + Vertex AI RAG Engine (managed corpus, `gemini-embedding-001`); pure-Python `pyyaml`/`jsonschema` build unchanged |
| **agent** | Reasoning loop, tools, routing, stream classifier, memory, guardrail, runtime entrypoint | Google ADK on Vertex AI Agent Engine; Gemini 2.5 Flash-Lite; Memory Bank + Sessions; Model Armor; `VertexAiRagRetrieval` |
| **stubs** | SAP/order/Snowflake tool backends + self-hosted MCP server + committed `openapi.json` | Cloud Run (FastAPI, no mangum); ADK `OpenAPIToolset` / Apigee MCP; Secret Manager |
| **infra** | Terraform core + escape hatches + OBO broker | `hashicorp/google` + `google-beta`, GCS backend, WIF for CI; OBO broker (Apigee/Cloud Run + Cloud STS) |
| **app** | Thin FastAPI driver that auths the user, streams from the agent, re-emits NDJSON | Cloud Run + Artifact Registry + Cloud Build; ESPv2/in-app Entra JWT validation |

---

## 2. Component decisions

### 2.1 Agent runtime (ADK + Agent Engine)

- **Framework:** Google **ADK** (v2.x, GA) is the direct Strands peer — `LlmAgent` + `FunctionTool` + `McpToolset` + `Runner.run_async`. **Correction:** ADK Python has **no `@tool` decorator** — pass a plain function in `tools=[...]` and ADK auto-wraps it as a `FunctionTool`.
- **Runtime:** **Vertex AI Agent Engine** (Agent Runtime). `register_operations` exposes `""` (standard), `"stream"` (`stream_query`), `"bidi_stream"`; deploy via `adk deploy agent_engine` (wraps `reasoning_engines.AdkApp`). Use the GA import `from vertexai import agent_engines` (not the legacy `vertexai.preview.reasoning_engines`).
- **Decision — Agent Engine vs Cloud Run:** Agent Engine is managed and deploys from **source** (Python-only), making the Dockerfile optional and tracing/sessions turnkey, **but has no CUSTOM_JWT inbound authorizer** and no user-managed container/health/streaming contract. **Cloud Run** keeps the exact container/`:8080`/header contract and inbound user-JWT propagation, at the cost of running the server yourself. This choice cascades into identity, packaging, and observability.
- **Stream classifier:** Strands event/stream shape differs from ADK `Event` objects — re-author `stream_steps.py`. The `_EVENT_NOISE_MARKERS`/`_parse_line` defensive sanitization (against leaked Strands reprs) can be **deleted** — ADK emits typed events.

### 2.2 Model — which Gemini replaces Nova Lite

- **Default:** **Gemini 2.5 Flash-Lite** (~$0.10/$0.40 per 1M tok, 1M context) — the cheap/fast Nova Lite analog for the triage/classification loop. Step up to Gemini Flash/Pro 3.x for harder reasoning.
- Bind by model string with `GOOGLE_GENAI_USE_VERTEXAI=TRUE` + project + location. Claude can be hosted via Model Garden + the **LiteLLM** connector if behavioral continuity is required.
- **requestMetadata join-key (softened caveat):** Vertex has a per-request **`labels`** field — queryable in the BigQuery request-response logging table — for **Gemini** models. Labels are **NOT supported for Claude/partner Model Garden** targets and are format-constrained (≤63 chars, lowercase/digits/`_`/`-`). So you do not necessarily lose the per-invocation-log join key; you lose it only on the Claude path.
- **Resolve** the existing code-vs-docs default disagreement (`claude-opus-4-8` in config vs Nova Lite in docs) during the port.

### 2.3 Managed memory

- **Sessions** (short-term) + **Memory Bank** (long-term, Gemini extraction + semantic retrieval), both **GA 2025-12-16**, wired via ADK `VertexAiSessionService` + `VertexAiMemoryBankService`. ADK `PreloadMemoryTool` auto-injects memories (the `<user_context>` analog).
- **Correction:** `RetrieveMemories` **does** expose `top_k` (default 3) + `similaritySearchParams`. The genuine gap is path-style **namespace templating** (`/facts/{actorId}`) + **per-namespace relevance-score floors** — Memory Bank scope is a free-form key-value map (`{user_id}`). Model facts/preferences/summaries as **distinct scopes/topics**. `session_id=None => stateless` still holds.

### 2.4 RAG / knowledge base

- **Vertex AI RAG Engine** managed corpus (auto chunk/embed/index/retrieve from `gs://`). **Agent Search** (formerly Vertex AI Search) is the turnkey alternative with built-in grounding/citation + doc-level ACLs.
- **Embeddings:** `gemini-embedding-001` (default 3072-dim, MRL-truncatable 768/1536/3072) replaces Titan v2. Full re-embed required (cheap — 3 docs); cannot emit exactly 1024 so index dimension changes regardless. MRL lets you **shorten existing vectors without re-embedding** — the AWS model+dimension lockstep largely dissolves.
- **Vector store:** let RAG Engine own **RagManagedDb** (managed Spanner) — for a 3-doc corpus the bucket+index layer disappears. Explicit-store alternatives: Vector Search 2.0 / "Agent Retrieval" (**Preview, allowlist, us-central1-only**), classic Vertex AI Vector Search (always-on `IndexEndpoint`, ~$700–800/mo), or AlloyDB/pgvector.
- **Ingest:** `rag.import_files` from `gs://<bucket>/kb/` returns an **LRO** you poll (the `start-ingestion-job` analog). **Correction:** `import_files` has **no exclude filter** — `uris` support inclusion globs only. Omit `index.yaml` via an inclusion glob (`gs://bucket/kb/**/*.md`), object-layout discipline, or client-side selection.
- **Retrieval tool:** ADK `VertexAiRagRetrieval` wrapping RAG Engine `retrieveContexts`; citations come back as `contexts[].text` + `source_uri` (`gs://`). **Correction:** at the direct SDK layer, `similarity_top_k` moved into `rag_retrieval_config=RagRetrievalConfig(top_k=k)`, `vector_distance_threshold` under `RagRetrievalConfig.Filter`. The ADK tool still exposes `similarity_top_k`/`vector_distance_threshold` as constructor args. Env var `RAG_CORPUS` replaces `KNOWLEDGE_BASE_ID`. Verify ADK multi-tool co-existence (the retrieval tool historically had to be the sole tool — isolate on a sub-agent if needed).
- **No Terraform resource for the corpus** — provision via Python SDK/REST; target the current `google-genai` SDK (legacy `vertexai.preview.rag` deprecated 2025-06-24). Pin the API version (`v1` vs `v1beta1`).
- **`concerns`/`aliases` scoping (enhancement):** GCP can finally **enforce** the intent AWS dropped. Use Vertex AI Vector Search `restricts`/`numeric_restricts` (AND across namespaces, OR within) or RAG Engine schema-first metadata filters (`RagDataSchema` + CEL, v1beta1, non-serverless). Net-new work: emit `concerns` as restrict tokens at ingest, pass restrict filters at query. `aliases` (query expansion) needs app-side rewriting. Wiring this likely forces **Vector Search direct** over the managed backend — an architecture fork.

### 2.5 Guardrails — Model Armor

- **Model Armor** template (prompt-injection & jailbreak detection, up to 10k tokens) on the Vertex/Gemini path, org baseline via **floor settings**, per-request via **templates** (by id). Gemini built-in safety filters complement. **GA.**
- **Real gap:** no async/out-of-band "stream while assessing" mode — Model Armor is **screen-then-pass** (synchronous). Confirm acceptable latency or design an explicit sanitize-then-stream flow. Wire as inline Vertex/Gemini integration + floor settings + templates, **not** a framework-auto-injected `guardrailConfig`. Keep the "apply only when fully configured" gate.

### 2.6 Tool / gateway layer

- **No single AgentCore-Gateway equivalent.** Compose: ADK `OpenAPIToolset` (in-process OpenAPI->tools, `operationId`->snake_case) and/or `McpToolset` over StreamableHTTP to a **self-hosted MCP server on Cloud Run**; **Apigee MCP** (GA, governed REST->MCP) + **Cloud API Registry** for enterprise governance; **Agent Gateway** (Preview) for mTLS + per-tool authz.
- **No managed gateway tool-ifies your backends** the way AgentCore did — you self-host the MCP server. The `<target>___<operationId>` naming is an AWS artifact (ADK uses snake_case `operationId`) and must be **re-wired** so ontology bindings + policy keys still line up.
- Use `McpToolset` (Python; `MCPToolset` is a deprecated wrapper) with `StreamableHTTPConnectionParams` (SSE/`from_server` is deprecated). The user JWT is forwarded as the bearer in toolset headers — **not automatic**, you plumb it.
- **Decision:** ADK calling Cloud Run directly with OIDC ID tokens (fewer hops, keeps the repo's minimalism) vs Apigee MCP + Cloud API Registry (centralized governance, auto-sync to Agent Registry).

### 2.7 Fine-grained authorization — the Cedar replacement (HONEST GAP)

- **There is NO managed GCP equivalent to AgentCore's Cedar policy engine** (the managed Cedar service is AWS Verified Permissions; GCP has none).
- **Substitutes:**
  - **Coarse:** IAM Conditions (CEL/ABAC) + Apigee `VerifyJWT`/`OAuthV2`/`Quota` policies + native MCP **IAM DENY policies** (`mcp.tools.call`, keyed on `tool.isReadOnly`/`resource.service`/`oauth client_id` — **Google-resource MCP servers only**, DENY-only attributes).
  - **Faithful ABAC:** self-host **OPA** or **Cedar-agent** on Cloud Run as an external **PDP** the self-hosted MCP server calls per tool invocation (preserves `principal=user`, deterministic, declaratively validated).
- **Decision:** quantify how rich the AgentCore Cedar policies actually are (entity relationships/conditions vs simple scope checks). If simple, Apigee + IAM Conditions suffice; if genuine ABAC, run the external engine. Agent Gateway per-tool authz is **Preview**.

### 2.8 End-user OBO identity (HONEST GAP — highest risk)

- **Keep Entra** as the inbound IdP via **Identity Platform / Workforce Identity Federation** (preserves users + `actor_id` partitioning off Entra `sub`). Migrating to Google identities is optional and larger.
- **CUSTOM_JWT inbound:** Agent Engine's principal is the **agent SA**, not the end user — there is **no first-class inbound authorizer** for a raw Entra user JWT. Substitute: an **ESPv2 / API Gateway** front door (`x-google-issuer`=Entra, `jwks_uri`=tenant JWKS, `audiences`=`api://<app>`), then call the agent with a Google identity. Simplest on **Cloud Run** where you own the request path. This shifts the trust boundary: "app holds zero cloud creds" weakens to "the gateway holds them." ESPv2-on-Cloud-Run needs `--allow-unauthenticated` and relocates the user JWT to `X-Forwarded-Authorization`. **Workforce Identity Federation is NOT the tool** for validating an `aud=api://<app>` bearer at your own endpoint.
- **OBO brokering:** **no managed on-behalf-of broker.** Build RFC 8693/7523 exchange against Entra (`on_behalf_of`) in an **Apigee custom policy (ServiceCallout)** or a **Cloud Run mediator**, injecting `Authorization: Bearer`; use **Cloud STS** for the federation half; ADK user-delegated OAuth puts the per-user token in `tool_context.state` (path version-dependent in ADK ≥1.17). This **defeats the AWS "agent carries no OBO code" win** — assign a named owner, a token caching/refresh/error-mapping design, and a security review. Preserve the **"no bearer => hard 401"** rule (RLS is meaningless without a real principal).

### 2.9 Data backend + NL->SQL + RLS

- **Decision — Snowflake vs BigQuery:**
  - **Option A (lowest drift):** keep **Snowflake** + **External OAuth** (Entra security integration, `upn`->Snowflake user, per-user RLS). The OBO token threads through unchanged; RLS stays Snowflake-side. Cortex Analyst over the `semantic_view` is unchanged.
  - **Option B (most native):** **BigQuery** + **Conversational Analytics / data agents** (NL->SQL, a **Looker semantic model** as the semantic-view analog) with **BigQuery row/column-level access policies** + Workforce Identity Federation.
- **Maturity caveat:** Conversational Analytics is mixed — the in-BigQuery experience + custom-app API/Python SDK are reported **GA**, but the standalone Conversational Analytics API and some publishing surfaces carry **Preview** caveats. Verify the exact surface for the production window.
- Either way, the **per-user token must reach the warehouse** for RLS — the OBO seam (2.8) is required regardless of backend.

### 2.10 Serverless tool hosting (stubs) — Cloud Run

- **Cloud Run** services (FastAPI under `uvicorn`, **delete mangum/`lambda_handler.py`**; CMD becomes `uvicorn app:app --port $PORT`).
- **sap/orders** (was `AuthType=AWS_IAM`): IAM invoker check on; caller mints a **Google-signed OIDC ID token** (audience = service URL) + holds `roles/run.invoker`. SigV4 has no GCP analog.
- **snowflake** (was `AuthType=NONE`): `--no-invoker-iam-check` (public); app validates the OBO bearer itself (401 if missing). In production front with **Apigee + internal ingress / VPC-SC / Cloud Armor** so only the gateway can reach it.
- **SDK packaging inverts:** `google-cloud-*` libraries are **NOT runtime-provided** — they must be packaged (boto3 was Lambda-provided). Keep the lazy-import-at-call-site pattern for test hermeticity.

### 2.11 Container packaging / architecture (REFUTATION)

- **Artifact Registry** (multi-arch, on-push scanning) — `gcr.io` is shut down, this is the only correct registry. Built by **Cloud Build/buildx**, consumed by Cloud Run/GKE. Agent Engine deploys from **source** (Python-only) and abstracts the image entirely.
- **Cloud Run does NOT run arm64.** The container contract requires **linux/amd64** (arm64-only fails with `exec format error`). The AWS mandatory-arm64 contract **inverts to mandatory-amd64** on Cloud Run — CI buildx must target `--platform linux/amd64` (or a multi-arch manifest that includes amd64). arm64 survives only on the **sourceless Agent Engine path** or on **GKE** (Axion/T2A node pools).

### 2.12 IaC — Terraform google provider

- **Backend:** GCS (native object-generation **locking** — the direct peer of S3 `use_lockfile`-without-DynamoDB).
- **Providers:** `hashicorp/google` + `google-beta` (the awscc-equivalent escape hatch for preview agent surfaces) + `time` + `archive`. Separate **Entra stack keeps `azuread`**.
- **Native resources** now exist for SLOs (`google_monitoring_slo`), dashboards, log metrics, alert policies — removing three of four AWS local-exec hacks.
- **Escape hatches remain** (`terraform_data` + `gcloud`/SDK local-exec, no drift detection): RAG **corpus** provisioning, Agent Engine deploy, **Agent Gateway** policies, **Agent Identity** OAuth connections, **Agent Registry** registration. The **OBO broker** lives in `infra` and is the highest-risk component.
- **Cold-start gates:** keep `time_sleep` for IAM propagation + `depends_on`/retry against Apigee/Agent Gateway latency — same technique, different races (re-tune empirically).

### 2.13 CI/CD

- **Workload Identity Federation** -> SA impersonation (`google-github-actions/auth`, CEL attribute conditions pinning repo/ref/environment/`pull_request`). Keyless federation parity preserved. `aws s3 cp` -> `gcloud artifacts` / `gsutil cp`; `repository_dispatch` cascade unchanged. The 6144-char policy split is moot (custom roles, different limits). Production gating via GitHub Environments + an environment-claim attribute condition.

### 2.14 Observability + evals

- **Tracing:** Cloud Trace + Cloud Monitoring via OTel; Agent Engine built-in tracing; ADK emits OTel `gen_ai` spans. Enable via `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true` (ADK) or `AdkApp(enable_tracing=True)` / `--trace_to_cloud` — **not** the generic `opentelemetry-instrument` launcher. `gen_ai.usage.*` is gated behind `OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental` and flagged experimental — **verify token attrs survive** (real action item; the custom metric is the fallback source of truth).
- **Token metric:** no EMF auto-extraction — emit explicitly via an OTel metrics exporter / Monitoring API (or a log-based metric). Low-card labels (`agent_id`, `model_id`); high-card ids as log fields. Keep the bare-except "never break a turn" wrapper.
- **Model-invocation logging:** Vertex request-response logging to **BigQuery** (per-endpoint, not a single account toggle) — embedding/summarization sub-calls under separate principals are **not** captured free. Identity tagging via `labels` (Gemini) / log fields.
- **PII masking (HONEST GAP):** no native pre-write log-sink mask. Choose mask-in-application, **Model Armor on the model-IO path** (most native, moves control out of the obs plane), or Pub/Sub->Dataflow->DLP->bucket (raw transits unmasked). None reproduce AWS's "first persisted record masked, permanently" declaratively.
- **Dashboards/alarms/SLOs:** Cloud Monitoring dashboards (PromQL/MQL) + alerting policies (multi-condition rollup replaces composite alarm; forecast/anomaly conditions — re-tune) + **`google_monitoring_slo`** (first-class, kills the CLI hack) + notification channels (email + Pub/Sub fan-out). Leaderboards via Log Analytics/BigQuery; FinOps via Looker Studio; `google_logging_metric` for KB-ingestion-FAILED.
- **Online evals (HONEST GAP):** Vertex AI Gen AI Evaluation Service has the judges (correctness/faithfulness/groundedness + trajectory/tool-selection) but is **batch/offline** — no auto-sample-and-parent-to-span control plane. Reproduce "online" as a scheduled Cloud Run job pulling sampled traces -> evaluate -> write scores to BigQuery/Monitoring joined by `trace_id` (parented-on-span lost). Note the AWS side is itself currently blocked (`AgentSpanMappingException`, ADR-0005).
- **Actor-resolver (HONEST GAP):** no native server-side custom-widget. Re-architect as a Cloud Run resolver behind a Looker Studio community connector (preserves render-time resolution) or a pre-materialized BigQuery `oid`->name lookup (simpler, stores names at rest). Graph `$batch` + Secret-Manager creds + raw-id fallback unchanged.

---

## 3. Identity, secrets, registry, storage (clean swaps)

| AWS | GCP | Notes |
|---|---|---|
| boto3 + SigV4 + IAM task role | google-cloud-* + ADC + service-account identity | `AWS_REGION` -> project + location (set explicitly) |
| Secrets Manager | Secret Manager | Container in TF without value; version injected out-of-band; Cloud Run native mount; `roles/secretmanager.secretAccessor` per secret |
| ECR | Artifact Registry | by digest; multi-arch; on-push scanning |
| S3 (specs/docs) | Cloud Storage | `google_storage_bucket_object` replaces `aws_s3_object` |
| IAM roles + inline policies | per-workload SAs + predefined/custom roles + IAM Conditions | `roles/run.invoker`, `roles/aiplatform.user`; rationale ports, mechanics rewritten |

---

## 4. Build order (suggested)

1. **infra bootstrap:** GCS state backend, Artifact Registry, GCS buckets, WIF for CI, per-workload SAs.
2. **knowledge:** GCS `kb/` + RAG corpus (SDK) + ingest LRO; keep the Python build/drift gate.
3. **stubs:** Cloud Run services (amd64) + self-hosted MCP server + `openapi.json`; OIDC/public auth postures.
4. **agent:** ADK agent (Gemini 2.5 Flash-Lite) + Memory Bank/Sessions + Model Armor + RAG tool; deploy to Agent Engine (or Cloud Run).
5. **OBO + authz seam:** Entra front door (ESPv2/in-app) + OBO broker (Apigee/Cloud Run + Cloud STS) + Cedar-replacement PDP. **(Highest risk — do early enough to de-risk, behind a feature gate.)**
6. **app:** Cloud Run FastAPI driver streaming from the agent; delete Strands sanitization.
7. **observability/evals:** Cloud Trace/Monitoring/Logging wiring + SLOs + scheduled eval pipeline.

---

## 5. Honest gaps (carry into every design review)

1. **Cedar per-tool authz** — no managed equivalent; coarse IAM/Apigee or self-hosted OPA/Cedar PDP.
2. **CUSTOM_JWT inbound + OBO -> warehouse RLS** — no managed broker; custom token-exchange you own; biggest re-architecture and top porting risk.
3. **Log PII pre-write masking** — no native log-sink mask; Model Armor or mask-in-app.
4. **Online evals parented-to-span** — batch/offline only; scheduled pipeline + `trace_id` join.
5. **Render-time actor resolution** — no custom-widget primitive; Cloud Run resolver + Looker connector or stored lookup.
6. **Cloud Run arch** — amd64-required (NOT arm64); arm64 only on Agent Engine source path / GKE.

These six, plus the **Snowflake-vs-BigQuery** and **Agent-Engine-vs-Cloud-Run** forks, are the decisions to settle before serious coding.

---

## Appendix A — Full capability mapping (28 concerns)

| # | Concern | AWS (bedrock-demo) | GCP-native (vertex-demo) | Fidelity |
|---|---|---|---|---|
| 1 | Agent framework / SDK | Strands (Agent + BedrockModel + MCPClient + @tool + AgentCoreMemorySessionManager) | Google ADK (LlmAgent + FunctionTool + McpToolset + Runner + VertexAiSession/MemoryBankService) | close |
| 2 | Managed agent runtime | Bedrock AgentCore Runtime (/invocations+/ping :8080, arm64, CUSTOM_JWT, NDJSON) | Vertex AI Agent Engine (`register_operations` stream → `stream_query`; `adk deploy agent_engine`); Cloud Run as substitute | close |
| 3 | Model (cheap/fast tier) | Nova Lite (`amazon.nova-lite-v1:0`) | Gemini 2.5 Flash-Lite (Pro/Flash for harder reasoning); Claude via Model Garden+LiteLLM | close |
| 4 | Managed memory | AgentCore Memory (events + SEMANTIC/SUMMARIZATION/USER_PREFERENCE, namespace templates, per-ns floors) | Agent Engine Sessions + Memory Bank (free-form scopes; `top_k` exists; templating/floors are the gap) | partial |
| 5 | RAG / KB corpus | Bedrock Knowledge Base (VECTOR) over S3 `kb/` | Vertex AI RAG Engine managed corpus; Agent Search alternative | close |
| 6 | Vector store | S3 Vectors bucket + index (1024-dim cosine) | RagManagedDb (managed Spanner) default; Vector Search 2.0 (Preview) / classic / AlloyDB alternatives | partial |
| 7 | Embedding model | Titan Text Embeddings v2 (1024-dim) | **`text-embedding-005`** (768-dim, GA) — `gemini-embedding-001` is "not allowed for use in Vertex RAG yet" (observed 2026-06); revisit | close |
| 8 | KB ingest source + publish | S3 data source + `aws s3 sync --exclude --delete` | GCS + `rag.import_files` + `gcloud storage rsync -r -d` (no exclude filter — inclusion globs only) | partial |
| 9 | KB ingestion job | `start/get-ingestion-job` poll loop | `import_files` LRO + `TransformationConfig(ChunkingConfig)`; stays a post-apply `make ingest` | close |
| 10 | Runtime KB retrieval tool | `search_policies` @tool via `bedrock-agent-runtime.retrieve` | **FunctionTool wrapping `rag.retrieval_query`** (the native `VertexAiRagRetrieval` 400s when mixed with function tools on Gemini — verified M2); `RAG_CORPUS` replaces `KNOWLEDGE_BASE_ID` | close |
| 11 | Chunk-level scoping (concerns/aliases) | `kb/index.yaml` concerns + aliases (authored but UNWIRED) | Vector Search `restricts`/`numeric_restricts` or RAG schema metadata filter — finally ENFORCE it (net-new) | partial |
| 12 | Guardrails / prompt-injection | Bedrock Guardrail (PROMPT_ATTACK, async stream, Strands-injected) | Model Armor template (floor settings + per-request templates); **synchronous** screen-then-pass | close |
| 13 | Tool gateway / OpenAPI→tools+MCP | AgentCore Gateway (`<target>___<op>`, single outbound cred, CUSTOM_JWT inbound) | **DECIDED (ADR-0001): Apigee X = single governed egress gateway** (AgentCore-Gateway analog); ADK in-process `OpenAPIToolset` (no self-hosted MCP server) | close |
| 14 | Fine-grained per-tool authz (Cedar) | AgentCore Policy Engine — Cedar ENFORCE, principal=user, per call | **DECIDED (ADR-0001): delegated to Snowflake RLS** — no PDP; Apigee adds only coarse `VerifyJWT`. Closed by delegation (AWS Cedar was already trivial) | close |
| 15 | Inbound identity (CUSTOM_JWT) | AgentCore CUSTOM_JWT authorizer (validates Entra user JWT, no cloud creds) | **DECIDED (ADR-0001): Apigee `VerifyJWT`** validates the Entra JWT at the egress plane (where the token is consumed) | close |
| 16 | On-behalf-of brokering (OBO) | AgentCore Identity OAuth2 provider (Entra TOKEN_EXCHANGE; agent carries no OBO code) | **DECIDED (ADR-0001): managed Apigee `ServiceCallout`** runs the Entra `on_behalf_of` exchange; agent carries no token code | close |
| 17 | Data backend + NL→SQL | Snowflake + Cortex Analyst over semantic_view; per-user RLS via OBO bearer | **DECIDED (D2): keep Snowflake + External OAuth** (Option A); Cloud Run stub + Cortex Analyst, RLS via the OBO bearer | close |
| 18 | Serverless tool hosting | 3 Lambdas + Function URLs (mangum; SigV4 / app-bearer) | Cloud Run (uvicorn, no mangum); OIDC ID token / `--no-invoker-iam-check`+app bearer | close |
| 19 | Container packaging / arch | arm64 (mandatory); ECR; buildx + TF cascade | Artifact Registry; **amd64 mandatory on Cloud Run** (arm64 only on Agent Engine source / GKE) | close |
| 20 | Secrets | AWS Secrets Manager (out-of-band value; reserved prefix) | Google Secret Manager (container w/o value; native Cloud Run mount; per-secret accessor) | exact |
| 21 | Object storage + registry | S3 artifacts bucket + ECR image | Artifact Registry (images by digest) + Cloud Storage (specs/docs) | exact |
| 22 | IaC + remote state | TF backend s3 (`use_lockfile`); aws ~>6.21 + awscc + time + archive | TF backend gcs (native locking); google + google-beta + time + archive | close |
| 23 | CI/CD federation | GitHub OIDC → AWS assume-role; `aws s3 cp`; repository_dispatch | Workload Identity Federation → SA impersonation; `gcloud artifacts`/`gsutil`; repository_dispatch unchanged | close |
| 24 | Cold-start propagation gates | `time_sleep` (gateway IAM propagation ~90s) | `time_sleep` + `depends_on`/retry vs Apigee/Agent Gateway latency (re-tune) | close |
| 25 | Token-usage metric | CloudWatch EMF (auto-extract from stdout JSON) | Cloud Monitoring custom metric via OTel exporter / Monitoring API (no auto-extract) | partial |
| 26 | Tracing / auto-instrumentation | ADOT auto-instrument → AgentCore Obs + X-Ray; gen_ai spans | Cloud Trace/Monitoring via OTel; Agent Engine built-in tracing; ADK gen_ai spans | close |
| 27 | Model-invocation logging | Bedrock model-invocation logging (account+region toggle, verbatim) | Vertex request-response logging to BigQuery (per-endpoint; sub-calls not free) | partial |
| 28 | Log PII masking | CloudWatch Logs data-protection policy (masked before first write) | **No native pre-write mask.** Cloud DLP mask-in-app / Model Armor on model path / Pub/Sub→Dataflow→DLP | **gap** |

Plus: Dashboards/alarms/SLOs (CloudWatch → Cloud Monitoring, **close** — 3/4 local-exec hacks become native TF), Online evaluations (**gap** — batch/offline), Actor-resolver render-time PII (**gap** — no custom-widget), IAM model (**partial**), End-user IdP (Entra retained, **close**).

---

## Appendix B — Key decisions to settle before coding

1. **Cedar per-tool authz (GAP):** coarse Apigee + IAM Conditions + MCP IAM DENY, vs self-hosted OPA/Cedar PDP on Cloud Run for faithful `principal=user` ABAC. First quantify how rich the existing Cedar policies are.
2. **OBO → warehouse RLS (HIGHEST RISK):** no managed broker; build RFC 8693/7523 exchange against Entra. Needs a named owner, token caching/refresh/error-mapping design, and a security review. Required whether you keep Snowflake or move to BigQuery.
3. **Data backend:** keep Snowflake + External OAuth (lowest drift) vs migrate to BigQuery + Conversational Analytics + BQ access policies (most native, Conversational Analytics has Preview surfaces).
4. **Inbound CUSTOM_JWT identity (GAP):** ESPv2/API Gateway front door vs in-app JWT validation on Cloud Run. Decide whether the "zero cloud creds in the app" property is load-bearing for the demo's security narrative.
5. **Container architecture (REFUTATION):** Cloud Run requires linux/amd64 — pick the runtime baseline (Agent Engine managed vs Cloud Run container) knowing arm64 inverts to amd64 and cascades into identity/packaging/observability.
6. **Runtime target:** Vertex AI Agent Engine (managed, sourceless, turnkey tracing/sessions, no CUSTOM_JWT inbound) vs Cloud Run (full contract control + inbound user-JWT, you run the server).
7. **Vector store + concerns filtering:** RAG-Engine-managed backend (right for 3 docs) vs Vector Search direct (to finally enforce `concerns`/`aliases`). Vector Search 2.0 is Preview/us-central1-allowlist.
8. **Model target:** Gemini 2.5 Flash-Lite (most native) vs Model Garden Claude via LiteLLM (minimize behavioral drift). Resolve the existing claude-opus-vs-Nova-Lite config/docs disagreement. `labels` join-key works for Gemini, not Claude.
9. **Online evaluations (GAP):** scores in BigQuery/Monitoring joined by `trace_id` (scheduled job) vs parented-on-span as a hard requirement (larger custom build). The AWS side is itself currently blocked.
10. **Log PII masking (GAP):** mask-in-app vs Model Armor on model-IO path vs Pub/Sub→Dataflow→DLP. None reproduce AWS's declarative "first record masked, permanently."
11. **Memory fidelity:** collapse the three named strategies + templating + floors into Memory Bank's free-form scopes + per-call `top_k`, vs treat explicit templating/tuning as a real requirement (re-engineering).
12. **Tool-exposure standardization:** ADK calling Cloud Run directly with OIDC (minimal) vs Apigee MCP + Cloud API Registry (governance, quota, auto-sync to Agent Registry).

---

## Appendix C — Open questions (to research / confirm)

1. Authoritative inbound-auth path for an Entra user JWT — can Identity Platform / WIF validate+forward the Entra v1 token, or is an ESPv2/API Gateway/Cloud Run `VerifyJWT` front door mandatory?
2. Who owns and builds the Entra OBO token-exchange flow (Apigee policy vs Cloud Run sidecar vs ADK middleware), and has it passed security review?
3. Can the SAP/Snowflake/order backends accept a Google STS-exchanged token (or an ADK user-delegated OAuth token), or do they require the original Entra-issued token?
4. Snowflake vs BigQuery: is keeping Snowflake + External OAuth acceptable, or is moving to BigQuery + Conversational Analytics + BQ access policies in scope? Confirm Conversational Analytics GA state for the production window.
5. Are Memory Bank, Model Armor (region filter quality), RAG Engine, Agent Gateway (Preview), Vector Search 2.0 (Preview/allowlist) all available in the target region(s) on the production timeline?
6. How deterministic/auditable must per-tool authz be? If declarative determinism is required, confirm acceptance of a self-hosted OPA/Cedar PDP.
7. Which agent-stack resources are covered by `google-beta` vs require `gcloud`/SDK local-exec (Agent Engine deploy, RAG corpus, Agent Gateway policies, Agent Identity OAuth connections, Agent Registry)?
8. Is "opaque oid in telemetry, name resolved at render time" a hard requirement (Cloud Run resolver + Looker connector), or is a pre-materialized `oid`→name lookup acceptable?
9. Is parented-score-on-span a hard requirement for evals, or is "scores in BigQuery/Monitoring joined by `trace_id`" acceptable?
10. Console/product naming for docs + IaC: umbrella (Gemini Enterprise Agent Platform / Agent Runtime / Agent Search) vs product (Vertex AI / Agent Engine / RAG Engine). APIs/SDK ids are unchanged.
11. Is the async "stream chunks while the guardrail assesses" UX required? Model Armor is synchronous — confirm acceptable latency or design sanitize-then-stream.
12. Should the deferred Snowflake key-pair (KEYPAIR_JWT) path and the unimplemented `order_actions GET /orders/{id}` read be implemented in the port, or remain deferred as on AWS?
