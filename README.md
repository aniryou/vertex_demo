# vertex-demo

An order-triage AI agent on a **fully Google Cloud native stack**: **Google ADK** + **Vertex AI
Agent Engine** + **Gemini** + **Vertex AI RAG Engine** + **Model Armor** + **Cloud Run** +
**Snowflake** + **Apigee** + **Terraform** (google provider).

A reference implementation of an enterprise agent pattern — a managed agent that calls governed
back-office tools **on behalf of the signed-in user**, with per-user data access enforced by the
system of record. The full stack runs end-to-end on GCP: the deployed agent reaches Apigee over a
**PSC interface**, runs **OBO → Snowflake per-user RLS** for data and **gateway identity** for
SAP / order-actions, all behind one Apigee plane.

> **runtime:** Vertex AI Agent Engine · **data:** Snowflake + Cortex Analyst · **gateway:** Apigee
> single governed egress plane (managed OBO via `ServiceCallout`) · **authz:** delegated to Snowflake RLS.
> Design docs: [`docs/architecture.md`](docs/architecture.md) ·
> [`docs/decisions.md`](docs/decisions.md) · [`docs/adr/`](docs/adr/) · [`docs/build-plan.md`](docs/build-plan.md) ·
> [`docs/architecture/`](docs/architecture/) (nine architecture diagrams — start with the
> [end-to-end lifecycle](docs/architecture/end-to-end.md)).
> **Configuration is entirely via environment variables** (GitHub Variables/Secrets in CI) — nothing
> environment-specific is hardcoded. See [Configuration](#configuration) and [`.env.example`](.env.example).

## What it does

An analyst asks the agent to triage an order. The agent reads orders and customers from Snowflake,
checks SAP credit, retrieves the relevant policy from a knowledge base, and flags risky orders.
Every back-office call is brokered **on behalf of the signed-in user** (Entra → Snowflake OBO), so
warehouse RBAC/RLS decides what each user sees. The system is organized as a five-stage pipeline
(`knowledge → agent → stubs → infra → app`) plus a shared `lib/` toolkit (`agent_kit`) the agent
consumes.

## How it works

| Concern | Binding |
|---|---|
| Agent framework | **Google ADK** (`LlmAgent` + `OpenAPIToolset` + `Runner`) |
| Managed runtime | **Vertex AI Agent Engine** |
| Model | **Gemini 2.5 Flash-Lite** |
| Managed memory | **Agent Engine Sessions + Memory Bank** |
| RAG / KB | **Vertex AI RAG Engine** (`text-embedding-005`) |
| Guardrails | **Model Armor** |
| Tool gateway | **Apigee X** — single governed egress plane (ADK `OpenAPIToolset`) |
| Fine-grained authz | **delegated to Snowflake RLS** (no PDP; Apigee coarse `VerifyJWT`) |
| Inbound user JWT | **Apigee `VerifyJWT`** at the egress plane |
| On-behalf-of (OBO) | **managed Apigee `ServiceCallout`** (Entra `on_behalf_of`) |
| Data + NL→SQL | **Snowflake + Cortex Analyst** (Cloud Run stub) |
| Tool hosting | **Cloud Run** (private, behind Apigee) |
| Registry / storage / secrets | **Artifact Registry / Cloud Storage / Secret Manager** |
| Observability / evals | **Cloud Trace / Monitoring** + Gen AI Eval Service |

The full component reference is in **[`docs/architecture.md`](docs/architecture.md)**; the design
rationale is in [`docs/decisions.md`](docs/decisions.md) and [`docs/adr/`](docs/adr/).

## The governance plane

Everything load-bearing flows from one decision: route **all** tool egress through **Apigee X as a
single governed gateway**, and **delegate per-user authorization to the target system** (see
[`docs/adr/0001`](docs/adr/0001-managed-obo-and-central-governance.md)):

1. **Fine-grained authorization** is **delegated to Snowflake RLS** — no separate policy engine.
   Apigee adds only a coarse `VerifyJWT`.
2. **On-behalf-of → per-user RLS** is a **managed Apigee `ServiceCallout`** running the Entra
   `on_behalf_of` exchange; the agent carries zero token code. No self-hosted broker.
3. **The inbound user JWT** is validated by **Apigee `VerifyJWT`** at the egress plane, where the
   token is consumed.

Backends are **private** (Cloud Run internal ingress, Apigee-PSC-only), so governance can't be
bypassed, and Apigee is the single pane for analytics + tracing.

## Repository structure

```text
vertex-demo/
├── knowledge/   # ontology + skills + KB → Cloud Storage + Vertex AI RAG Engine
├── lib/         # agent_kit — agent-agnostic ADK + Vertex toolkit (Apigee, identity, RAG)
├── agent/       # Google ADK agent on Vertex AI Agent Engine (Gemini); thin agent_kit consumer
├── stubs/       # FastAPI tool services on Cloud Run (private; behind Apigee)
├── infra/       # Terraform (google provider) + the Apigee egress gateway bundles + scripts
├── app/         # FastAPI Entra sign-in client (the demo driver)
└── docs/        # architecture + decisions (start here: decisions.md, adr/)
```

## Configuration

Everything environment-specific comes from **environment variables** — no GCP project, Entra
tenant/app IDs, Snowflake account, or resource IDs are hardcoded. Copy [`.env.example`](.env.example)
to `.env` (gitignored) for local runs; in CI, supply the same names as **GitHub Variables** (non-secret)
and **GitHub Secrets** (sensitive).

| Group | Examples (see `.env.example` for the full list) | Where |
|---|---|---|
| GCP | `GCP_PROJECT_ID`, `GCP_PROJECT_NUMBER`, `GCP_REGION`, `RAG_CORPUS`, `AGENT_ENGINE_ID`, `TF_STATE_BUCKET` | GitHub **Variables** |
| Entra (IdP) | `ENTRA_TENANT_ID`, `ENTRA_AGENT_APP_ID`, `ENTRA_SNOWFLAKE_APP_ID`, `ENTRA_*_SCOPE`, `ENTRA_TEST_USER` | GitHub **Variables** |
| Snowflake / Apigee | `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_HOST`, `APIGEE_BASE`, `APIGEE_HOST` | GitHub **Variables** |
| **Secrets** | `ENTRA_AGENT_CLIENT_SECRET`, `ENTRA_TEST_PASSWORD`, any Snowflake credential | GitHub **Secrets** / Secret Manager |

The Apigee proxy bundles under `infra/apigee/*/apiproxy/` use `__PLACEHOLDER__` tokens (e.g.
`__ENTRA_TENANT_ID__`, `__SAP_STUB_URL__`) that a deploy step substitutes from these env vars before
import — see [`infra/apigee/README.md`](infra/apigee/README.md). Secrets are never committed: the
Entra client secret lives in an Apigee KVM, Snowflake credentials in Secret Manager.
