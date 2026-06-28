# vertex-demo

A GCP-native re-implementation of the AWS [`bedrock-demo`](../bedrock-demo) order-triage agent,
built on a **fully Google Cloud native stack**: **Google ADK** + **Vertex AI Agent Engine** +
**Gemini** + **Vertex AI RAG Engine** + **Model Armor** + **Cloud Run** + **Snowflake** + **Apigee** +
**Terraform** (google provider).

A reference implementation of an enterprise agent pattern — a managed agent that calls governed
back-office tools **on behalf of the signed-in user**, with per-user data access enforced by the
system of record. The full stack was built and validated end-to-end on GCP (the deployed agent
reaches Apigee over a **PSC interface**, runs **OBO → Snowflake per-user RLS** for data and
**gateway identity** for SAP / order-actions, all behind one Apigee plane).

> **runtime:** Vertex AI Agent Engine · **data:** Snowflake + Cortex Analyst · **gateway:** Apigee
> single governed egress plane (managed OBO via `ServiceCallout`) · **authz:** delegated to Snowflake RLS.
> Design docs: [`docs/aws-to-gcp-mapping.md`](docs/aws-to-gcp-mapping.md) ·
> [`docs/decisions.md`](docs/decisions.md) · [`docs/adr/`](docs/adr/) · [`docs/build-plan.md`](docs/build-plan.md).
> **Configuration is entirely via environment variables** (GitHub Variables/Secrets in CI) — nothing
> environment-specific is hardcoded. See [Configuration](#configuration) and [`.env.example`](.env.example).

## What we're porting

`bedrock-demo` is an order-triage AI agent on Amazon Bedrock AgentCore: an analyst asks it to
triage an order; it reads orders/customers from Snowflake, checks SAP credit, retrieves policy
from a Knowledge Base, and flags risky orders — every backend call **authorized by Cedar** and
brokered **on-behalf-of the signed-in user** (Entra → Snowflake OBO), so warehouse RBAC/RLS
decides what each user sees. It is organized as a 5-folder pipeline
(`knowledge → agent → stubs → infra → app`).

## Strategy: keep the seams, swap the bindings

The 5-folder pipeline is cloud-agnostic by design — so `vertex-demo` keeps the same shape and
re-binds each folder to GCP.

| Concern | AWS (bedrock-demo) | GCP-native (vertex-demo) | Fidelity |
|---|---|---|---|
| Agent framework | Strands Agents SDK | **Google ADK** | close |
| Managed runtime | Bedrock AgentCore Runtime | **Vertex AI Agent Engine** (or Cloud Run) | close |
| Model | Nova Lite | **Gemini 2.5 Flash-Lite** | close |
| Managed memory | AgentCore Memory | **Agent Engine Sessions + Memory Bank** | partial |
| RAG / KB | Bedrock Knowledge Base (S3 Vectors) | **Vertex AI RAG Engine** (`gemini-embedding-001`) | close |
| Guardrails | Bedrock Guardrails (PROMPT_ATTACK) | **Model Armor** | close |
| Tool gateway | AgentCore Gateway | **Apigee X — single governed egress plane** (ADK `OpenAPIToolset`, no MCP server) | close |
| Fine-grained authz | **Cedar policy engine** | **delegated to Snowflake RLS** (no PDP; Apigee coarse `VerifyJWT`) | close |
| Inbound user JWT | AgentCore CUSTOM_JWT | **Apigee `VerifyJWT`** at the egress plane | close |
| On-behalf-of (OBO) | AgentCore Identity token exchange | **managed Apigee `ServiceCallout`** (Entra `on_behalf_of`) | close |
| Data + NL→SQL | Snowflake + Cortex Analyst | **Snowflake + Cortex Analyst** (kept; Cloud Run stub) | close |
| Tool hosting | Lambda + Function URLs | **Cloud Run** | close |
| Registry / storage / secrets | ECR / S3 / Secrets Manager | **Artifact Registry / Cloud Storage / Secret Manager** | exact |
| Observability / evals | CloudWatch / X-Ray / EMF | **Cloud Trace / Monitoring** + Gen AI Eval Service | close |

Full per-capability table (28 concerns), per-component decisions, the honest gaps, key
decisions, and open questions are in **[`docs/aws-to-gcp-mapping.md`](docs/aws-to-gcp-mapping.md)**.

## The hard parts (now resolved — see [`docs/adr/0001`](docs/adr/0001-managed-obo-and-central-governance.md))

Most of the stack is a near-1:1 swap onto GA components. The three areas that were genuine
re-architecture have been settled by routing **all** tool egress through **Apigee X as a single
governed gateway** (the AgentCore-Gateway analog) and **delegating per-user authorization to the
target**:

1. **Fine-grained authorization** → **delegated to Snowflake RLS**; no PDP. Apigee adds only a
   coarse `VerifyJWT`. (Justified: the AWS Cedar policy was already near-trivial.)
2. **On-behalf-of → per-user RLS** → a **managed Apigee `ServiceCallout`** runs the Entra
   `on_behalf_of` exchange; the agent carries zero token code. No self-hosted broker.
3. **Inbound user JWT** → validated by **Apigee `VerifyJWT`** at the egress plane, where the token
   is consumed.

Backends are **private** (Cloud Run internal ingress, Apigee-PSC-only), so governance can't be
bypassed, and Apigee is the single pane for analytics + tracing. Settled forks: **Agent Engine**
(runtime) and **Snowflake** (data).

## Repository structure

```text
vertex-demo/
├── knowledge/   # ontology + skills + KB → Cloud Storage + Vertex AI RAG Engine
├── agent/       # Google ADK agent on Vertex AI Agent Engine (Gemini); tools call Apigee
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
