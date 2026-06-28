# vertex-demo

A working **order-triage AI agent** on a **fully Google Cloud native stack** — **Google ADK** +
**Vertex AI Agent Engine** + **Gemini** + **Vertex AI RAG Engine** + **Model Armor** + **Cloud Run**
+ **Apigee X** + **Snowflake** + **Terraform** (google provider). An analyst asks the agent to triage
an order; it reads orders/customers from Snowflake, checks SAP credit, retrieves the governing policy
from a managed RAG corpus, and flags risky orders.

The point of the demo is the **governance seam**: every back-office call leaves the agent through
**one Apigee gateway** and is brokered **on behalf of the signed-in user** (Entra → Snowflake OBO), so
the **system of record decides what each user can see** — fine-grained authorization is delegated to
Snowflake row-level security, not engineered into the agent. The deployed agent reaches Apigee over a
**PSC interface**; per-user data uses **OBO → Snowflake RLS**, while SAP / order-actions use the
**gateway's own identity** — all behind a single governed plane.

> **runtime:** Vertex AI Agent Engine · **data:** Snowflake + Cortex Analyst · **gateway:** Apigee X
> single governed egress (managed OBO via `ServiceCallout`) · **authz:** delegated to Snowflake RLS.
> Design docs: [`docs/architecture.md`](docs/architecture.md) · [`docs/decisions.md`](docs/decisions.md)
> · [`docs/adr/`](docs/adr/) · [`docs/build-plan.md`](docs/build-plan.md) ·
> [**nine architecture diagrams**](docs/architecture/) (start with the
> [end-to-end lifecycle](docs/architecture/end-to-end.md)).
> **Configuration is entirely via environment variables** — see [Configuration](#configuration) and
> [`.env.example`](.env.example).

## The components

Six top-level folders — a five-stage pipeline plus the shared `lib/` toolkit the agent builds on —
each with its own `README.md` (full docs) and `CLAUDE.md` (operating notes). This root README is the hub.

| Folder | Role | Key hand-off |
|---|---|---|
| [`knowledge/`](knowledge/README.md) | Ontology + skills + KB policy docs (source of truth) | KB docs → Cloud Storage → ingested into the **RAG corpus** |
| [`lib/`](lib/README.md) | `agent_kit`: agent-agnostic ADK + Vertex toolkit (Apigee client · identity · RAG) | consumed by `agent/` (and future agents); shipped to Agent Engine with it |
| [`agent/`](agent/README.md) | Google ADK agent on **Vertex AI Agent Engine** (a thin `agent_kit` consumer) | deployed engine forwards the user JWT; calls the stubs **through Apigee** |
| [`stubs/`](stubs/README.md) | Back-office tool services — SAP · order-actions · Snowflake | private **Cloud Run** services; serve as Apigee's PSC-only backends |
| [`infra/`](infra/README.md) | **Terraform** (google provider) + the **Apigee** egress gateway bundles + scripts | provisions the live GCP stack; the Apigee proxies front the stubs |
| [`app/`](app/README.md) | FastAPI **Entra sign-in** client (the demo driver) | Entra user JWT → the deployed Agent Engine runtime |

The flow is a pipeline: **knowledge** is the upstream source of truth → **agent** (a thin consumer of
the shared **lib**) reasons and calls **stubs** through Apigee → **infra** provisions the live stack
and the gateway → **app** drives the deployed runtime as a signed-in user.

## Architecture

### System architecture — the end-to-end lifecycle

![vertex-demo end-to-end lifecycle on Google Cloud](docs/architecture/end-to-end-architecture.svg)

> The whole system in one frame (start here): the live request spine (`R1–R7`) with a build/deploy
> tributary above and an observe tributary below. **Snowflake and Microsoft Entra sit outside the
> Google Cloud boundary** (external dependencies). This is one of **nine GCP-native plane diagrams**
> generated from [`docs/architecture/specs.json`](docs/architecture/specs.json) — see the
> [diagram index](docs/architecture/README.md) for the [data plane](docs/architecture/data-plane.md),
> [agent](docs/architecture/agent-architecture.md),
> [security](docs/architecture/security-architecture.md),
> [knowledge](docs/architecture/knowledge-architecture.md),
> [memory](docs/architecture/memory-architecture.md),
> [observability](docs/architecture/observability-architecture.md),
> [evaluation](docs/architecture/evaluation-architecture.md), and
> [devops](docs/architecture/devops-architecture.md) cross-sections. **Edit the spec, never the SVG.**

### The stack

| Concern | Binding |
|---|---|
| Agent framework | **Google ADK** (`LlmAgent` + function tools + `Runner`) |
| Managed runtime | **Vertex AI Agent Engine** (sourceless deploy; PSC interface for private egress) |
| Model | **Gemini 2.5 Flash-Lite** |
| Managed memory | **Agent Engine Sessions + Memory Bank** |
| RAG / KB | **Vertex AI RAG Engine** — Serverless, `text-embedding-005` |
| Guardrails | **Model Armor** on the model path |
| Tool gateway | **Apigee X** — the single governed egress plane |
| Fine-grained authz | **delegated to Snowflake RLS** (no PDP; Apigee adds only a coarse `VerifyJWT`) |
| On-behalf-of (OBO) | **managed Apigee `ServiceCallout`** (Entra `on_behalf_of`) |
| Data + NL→SQL | **Snowflake + Cortex Analyst** (behind a private Cloud Run stub) |
| Tool hosting | **Cloud Run** (private, internal ingress, PSC-only behind Apigee) |
| Identity provider | **Microsoft Entra ID** (Snowflake External OAuth trusts Entra, not Google) |
| Registry / storage / secrets | **Artifact Registry · Cloud Storage · Secret Manager** |
| Observability / evals | **Cloud Trace · Cloud Monitoring · BigQuery** + Gen AI Evaluation Service |

### One triage request (the data plane)

The analyst signs in via Entra and asks the agent to triage an order. The agent screens the turn
through Model Armor, retrieves policy from the RAG corpus (a direct Vertex call), then makes its
tool calls **through Apigee** — forwarding the user JWT and holding **zero token code**. Apigee
brokers the identity per target: a per-user OBO bearer for Snowflake, the gateway's own identity for
SAP / order-actions.

```mermaid
sequenceDiagram
    autonumber
    actor A as Analyst
    participant APP as Cloud Run app · Entra sign-in
    participant AE as Agent Engine · ADK + Gemini
    participant MA as Model Armor
    participant RAG as Vertex AI RAG Engine
    participant GW as Apigee X · VerifyJWT
    participant SF as Cloud Run · snowflake stub
    participant SNOW as Snowflake · Cortex Analyst + RLS
    participant SAP as Cloud Run · SAP / order-actions

    A->>APP: sign in (Entra) · "Triage order O-1003"
    APP->>AE: streamQuery — user JWT in session state
    AE->>MA: screen the model turn (prompt-injection)
    AE->>RAG: search_policies (direct Vertex call)
    RAG-->>AE: governing policy passages
    Note over AE,GW: tool egress over the Agent Engine PSC interface
    AE->>GW: query_orders — forward the user JWT
    GW->>GW: VerifyJWT, then ServiceCallout (Entra on_behalf_of)
    GW->>SF: inject the Snowflake-scoped bearer (OAUTH)
    SF->>SNOW: Cortex Analyst NL→SQL · per-user RLS
    SNOW-->>AE: rows — as the signed-in user
    AE->>GW: get_credit_status / flag_order
    GW->>GW: VerifyJWT then GoogleIDToken (proxy SA)
    GW->>SAP: call on the gateway identity
    SAP-->>AE: credit status / order flagged
    AE-->>A: streamed triage result
```

### Build & deploy

The stack is provisioned with **Terraform** plus a few **post-apply scripts** for the surfaces that
have no Terraform resource (the RAG corpus, the Agent Engine deploy, the Apigee proxy bundles). A
single-command, path-filtered **GitHub Actions + Workload Identity Federation** pipeline (keyless) is
the planned follow-up — see the [devops plane](docs/architecture/devops-architecture.md).

```mermaid
flowchart LR
    subgraph prov["Provision · Terraform"]
        direction TB
        boot["infra/bootstrap<br/>APIs · WIF · GCS state"]
        tf["infra/terraform<br/>Artifact Registry · buckets · SAs · VPC"]
        boot --> tf
    end
    kb["knowledge → Cloud Storage<br/>+ RAG corpus (rag_corpus.py)"]
    stubs["stubs/deploy.sh<br/>Cloud Run · amd64 · private"]
    apigee["infra/apigee<br/>import proxies + PSC"]
    ae["agent/scripts/deploy_agent_engine.py<br/>Agent Engine + PSC-I"]
    live(["Live stack · OBO → Snowflake RLS"])

    tf --> kb
    tf --> stubs
    stubs --> apigee
    kb --> ae
    apigee --> ae
    ae --> live
```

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
├── docs/        # architecture.md · decisions.md · adr/ · build-plan.md · architecture/ (diagrams)
└── .env         # the SINGLE config file for the whole stack (gitignored)
```

## Setup & usage

**Prerequisites**

- A **GCP project** with the required APIs enabled (`aiplatform`, `run`, `apigee`,
  `artifactregistry`, `secretmanager`, `cloudtrace`, `monitoring`, `bigquery`, `iam`, `sts`,
  `vectorsearch`).
- A **Snowflake account** with Cortex Analyst and an Entra-trusting `EXTERNAL_OAUTH` integration
  (for the per-user OBO data path).
- A **Microsoft Entra tenant** with the agent + Snowflake app registrations (for OBO sign-in).
- The single root **`.env`** (gitignored) — copy [`.env.example`](.env.example), fill it, and source
  it with `set -a; . ./.env; set +a`.
- Tooling: **Terraform**, **uv**, and the **gcloud** CLI.

**Provision & deploy** — there is no single `make deploy` yet (the path-filtered CI/CD pipeline is the
M6 follow-up); the happy path is Terraform plus post-apply scripts, in order:

1. **Core infra** — `terraform -chdir=infra/bootstrap apply`, then `terraform -chdir=infra/terraform apply`.
2. **Knowledge + RAG** — publish `knowledge/kb/` to Cloud Storage, then create + ingest the corpus
   with [`infra/scripts/rag_corpus.py`](infra/scripts/rag_corpus.py).
3. **Tool stubs** — [`stubs/deploy.sh`](stubs/deploy.sh) (one amd64 image; private Cloud Run).
4. **Apigee gateway** — substitute the proxy bundles' `__PLACEHOLDER__` tokens and import them; see
   [`infra/apigee/README.md`](infra/apigee/README.md).
5. **Agent** — [`agent/scripts/deploy_agent_engine.py`](agent/scripts/deploy_agent_engine.py) (creates
   the PSC-interface engine that can reach the private Apigee).
6. **Validate end-to-end** — [`agent/scripts/test_deployed_apigee.py`](agent/scripts/test_deployed_apigee.py)
   drives the deployed agent through Apigee into the real backends (OBO → Snowflake RLS, SAP, flag).

Run the agent **locally** against live Gemini + the RAG corpus, no deploy needed:
[`agent/scripts/run_local.py`](agent/scripts/run_local.py). Each component also runs standalone — see
its folder README. The deployed app driver (`app/`) and the CI/CD pipeline are tracked follow-ups
(M5 / M6 in [`docs/build-plan.md`](docs/build-plan.md)).

## Key journeys

**1 · Provisioning order.** `infra/bootstrap` (APIs, WIF, the GCS state bucket) is applied *before*
the main `infra/terraform` stack. A few surfaces have **no Terraform resource** and are created as
post-apply steps (SDK/REST): the RAG corpus, the Agent Engine deploy, the Apigee proxy bundles, the
Entra registrations, and the Snowflake `EXTERNAL_OAUTH` integration.

**2 · One triage request.** See the [sequence above](#one-triage-request-the-data-plane): sign-in →
Model Armor → RAG policy → Apigee (OBO to Snowflake as the user; gateway identity to SAP/orders) →
streamed result. The agent forwards the user JWT and holds no token code.

**3 · The two-user OBO demo (the headline).** User A and User B both ask *"Triage order O-1003."*
Because the order read runs **as the user** (OBO → Snowflake), a row-access policy admits A and denies
B — while *"What is customer C-001's credit?"* succeeds for both (SAP is called on the gateway
identity). A missing/forged bearer **hard-401s at Apigee `VerifyJWT`**, and a direct-to-Cloud-Run call
is refused (the backends are PSC-only). The OBO → Snowflake-RLS chain is validated end-to-end.

**4 · A change ships to the live stack (planned).** The M6 target is path-filtered **GitHub Actions**
authenticating to GCP via **Workload Identity Federation** (keyless), with a **human-gated**
`terraform apply` and the post-apply deploys — no long-lived keys.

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
import. Secrets are never committed: the Entra client secret lives in an Apigee KVM, Snowflake
credentials in Secret Manager.

## Further reading

- **Component docs** — each folder's `README.md` (full docs) and `CLAUDE.md` (operating notes):
  [knowledge](knowledge/README.md) · [lib](lib/README.md) · [agent](agent/README.md) ·
  [stubs](stubs/README.md) · [infra](infra/README.md) · [app](app/README.md).
- **Architecture** — [`docs/architecture.md`](docs/architecture.md) (component reference) and the
  [nine diagrams](docs/architecture/README.md) under `docs/architecture/`.
- **Decisions** — [`docs/decisions.md`](docs/decisions.md) (ADR log) +
  [`docs/adr/0001`](docs/adr/0001-managed-obo-and-central-governance.md) (managed OBO + central governance).
- **Build sequence** — [`docs/build-plan.md`](docs/build-plan.md) (M0–M6, with what is built vs. follow-up).
