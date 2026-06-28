
![Observability plane — Cloud Trace / Monitoring / BigQuery](observability-architecture.svg)

This plane is a focused zoom into the **observability control plane** of vertex-demo: what the runtime and egress gateway emit, and the Cloud Trace / Cloud Monitoring / BigQuery sinks they feed. It is intentionally narrow — the live request spine (analyst → app → Agent Engine → Apigee → Snowflake/SAP/orders), the build/deploy tributary, and the RAG path live in the **end-to-end** view and are not redrawn here.

**Legend** (icons L→R): **Agent Engine** (Vertex, ADK gen_ai OTel spans) · **Gemini** (Vertex, token usage) · **agent_kit metric** (Python helper) · **Apigee X** (single egress gateway) · **Cloud Run backend** (tool stub) · **Vertex req-resp log** · **Cloud Trace** · **Cloud Logging** · **Cloud Monitoring** · **BigQuery** · **Dashboards / SLOs / Alerting policies** (Monitoring) · **Gen AI Eval** (Vertex). Edge kinds: **req** (thick dark = request/data) · **id** (blue dashed = identity/token/secret) · **sup** (thin grey = supporting/telemetry). Every edge on this plane is `sup` — it is all telemetry.

## How to read it

1. **gen_ai spans** — Agent Engine (ADK) emits OTel `gen_ai` spans to **Cloud Trace**. Tracing is turned on with `AdkApp(enable_tracing=True)` / `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true`, **not** the generic `opentelemetry-instrument` launcher.
2. **traceparent** — **Apigee X** propagates the W3C `traceparent` header, so the Apigee span attaches to the same trace as the ADK spans.
3. **backend span** — the **Cloud Run backend** stub's span joins too, so ADK + Apigee + backend form **one end-to-end trace** in Cloud Trace.
4. **token metric** — `agent_kit` emits an **explicit token/cost metric** to **Cloud Monitoring** via an OTel/Monitoring exporter. Labels are kept low-cardinality (`agent_id` / `model_id`); high-cardinality ids go to log fields, not metric labels. Emission is wrapped so it **never breaks a turn**, and this custom metric is the source of truth because `gen_ai.usage.*` attributes are still experimental. (Gemini's per-request `labels` and the `usage` edge into the wrapper supply the join key.)
5. **per-endpoint** — **Vertex request-response logging** writes model IO **per-endpoint** to **BigQuery**.
6. **analytics export** — **Apigee Analytics** (custom dimensions: tool name, `actor_id`) exports to **BigQuery**, sitting alongside the request-response table.
7. **dashboards** — **Cloud Monitoring** drives **Dashboards**, **SLOs** (`google_monitoring_slo`), and **Alerting policies** with **notification channels**; `latency` from Cloud Trace feeds it. Cloud Logging captures structured logs (the high-cardinality ids, and a noted **pre-write PII-masking gap** — no native log-sink mask).
8. **sampled traces** — a scheduled **Gen AI Eval** job pulls sampled traces from Cloud Trace, evaluates them offline (correctness / faithfulness / groundedness + trajectory / tool-selection), and writes **scores** back to BigQuery joined by `trace_id` (reproducing "online" evals, which the Gen AI Evaluation Service does not do natively).

## Provenance

- **Tracing / token metric / req-resp logging / dashboards-SLOs-evals** — `docs/architecture.md` § "Observability + evals" and § "Tool gateway — Apigee X" (traceparent end-to-end trace; Apigee Analytics → BigQuery).
- **enable_tracing / traceparent / custom token metric is source of truth** — `agent/CLAUDE.md` ("Tracing:" note) and `agent/src/order_triage/` (the ADK runtime + `agent_kit` consumer).
- **agent_kit metric helper** — `lib/` (`agent_kit`, the agent-agnostic plumbing).
- **Apigee Analytics custom dimensions + Cloud Monitoring metrics** — `docs/decisions.md` **D4** and `docs/adr/0001-managed-obo-and-central-governance.md` § Decision item 7; `infra/apigee/README.md` (`StatisticsCollector` / analytics → BigQuery, listed under governance polish).
- **SLOs / dashboards / alert policies as native Terraform** — `docs/architecture.md` § "Infrastructure — Terraform" (`google_monitoring_slo`, dashboards, log metrics, alert policies).
- **Log PII-masking gap + offline-only Gen AI Eval (scheduled job → BigQuery by trace_id)** — `docs/architecture.md` § "Known limitations" (items 1 and 2).
- **M6 observability milestone** — `docs/build-plan.md` M6 (end-to-end Cloud Trace via `traceparent`; Apigee dashboards in Cloud Monitoring; token/cost custom metric; Gen AI Eval scheduled job).
