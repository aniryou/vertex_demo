# CLAUDE.md — mono-repo root

`vertex-demo` is an order-triage agent on a GCP-native stack. Each top-level
folder has its **own `CLAUDE.md`** — read the folder's file when you work in it; this root file
only covers what spans folders.

| Folder | What it is | Folder brief |
|---|---|---|
| `knowledge/` | ontology + skills + KB (source of truth) → GCS + Vertex AI RAG Engine | `knowledge/CLAUDE.md` |
| `lib/` | `agent_kit` — agent-agnostic ADK + Vertex toolkit (consumed by `agent/`) | `lib/CLAUDE.md` |
| `agent/` | Google ADK agent on Vertex AI Agent Engine (Gemini); thin `agent_kit` consumer | `agent/CLAUDE.md` |
| `stubs/` | 3 FastAPI tool services on Cloud Run (private, behind Apigee) | `stubs/CLAUDE.md` |
| `infra/` | Terraform (google provider) + the Apigee egress gateway | `infra/CLAUDE.md` |
| `app/` | FastAPI Entra sign-in client (the demo driver) | `app/CLAUDE.md` |

The pipeline: **knowledge → agent → infra → live**, with **stubs** as the tool backends and **app**
driving the deployed runtime; **lib/** (`agent_kit`) is the shared toolkit `agent/` consumes, not a
pipeline stage. Decisions are in [`docs/decisions.md`](docs/decisions.md) and
[`docs/adr/`](docs/adr/); the build sequence is in [`docs/build-plan.md`](docs/build-plan.md).

> **Status: built (M0–M4 on GCP); app/ (M5) and M6 are follow-ups.** See
> [`docs/build-plan.md`](docs/build-plan.md).

## Architecture invariants (do not violate)

- **Apigee X is the single governed egress gateway** for every tool call. The agent never calls a
  backend directly; backends are **private Cloud Run** reachable only via Apigee PSC.
- **The agent forwards the inbound Entra user JWT as the bearer and holds NO token code.** OBO is a
  managed Apigee `ServiceCallout` (Entra `on_behalf_of`), not code in the agent or stubs.
- **Authorization is delegated to the target.** Snowflake RLS/RBAC decides per-user data access;
  there is **no** Cedar/OPA/PDP. Apigee adds only coarse `VerifyJWT`.
- **Snowflake stub:** "no bearer ⇒ hard 401"; forward the OBO bearer with
  `X-Snowflake-Authorization-Token-Type: OAUTH`.
- The Entra `sub` is a **memory-partition key only, never an authorization input**.
- Two egress identities: **Snowflake = user (OBO)**, **SAP/orders = gateway identity** (Apigee
  `<GoogleIDToken>` from the proxy SA).

## Cross-folder facts

- **One config file: the root `.env`** (gitignored; see `.env.example`). `infra/` and `app/` read it
  as `../.env`. Holds GCP, Entra, Snowflake, and Apigee config; never commit it.
- **Secrets** (Entra middle-tier client secret, Snowflake creds) live in **Secret Manager**, created
  in Terraform without a value and injected out-of-band.
- **Decisions live in `docs/decisions.md` + `docs/adr/`**, not in code. Keep them current.

## Conventions

- **Prefer managed GCP services / declarative config over custom code** (each folder restates this).
  Push fine-grained authz down to the system of record. Centralize governance in Apigee.
- Comments state the code's *current* what/why/how — never how it got there.
- **Architecture diagrams are generated** from `docs/architecture/specs.json` by the
  `architecture-skill` renderer — edit the spec and re-run; never hand-edit the `.svg`/`.png`/`.drawio`.
- Branch off `main`; conventional commit subjects (`feat(agent):`, `feat(lib):`, `docs:`, `chore:`).
