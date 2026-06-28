# Architecture diagrams — vertex-demo order-triage

Nine **Google-Cloud-style** diagrams of the order-triage agent: the **[end-to-end lifecycle](end-to-end.md)
hero (start here)** — the whole system in one frame (build `B1–B5` · request `R1–R7` · observe +
a loop-back) — its detailed **[data plane](data-plane.md)** sibling, and **seven** orthogonal
cross-sections of the running system (agent, knowledge, security, memory, observability,
evaluation, devops). Every box is a real Google Cloud / Snowflake / Entra / GitHub service.

All nine are generated from one editable source — [`specs.json`](specs.json) — by the
**`architecture-skill`** renderer (official provider icons, left → right, orthogonal connectors,
grouped trust zones, a numbered request flow). Each plane ships three ways from that source: a
self-contained **`.svg`** (icons embedded, renders inline on GitHub — what these pages embed), a
**`.png`** raster, and an editable **[`.drawio`](https://app.diagrams.net)** (drag/recolour/reconnect
in draw.io desktop, app.diagrams.net, or the VS Code "Draw.io Integration" extension). One combined
multi-tab [`architecture.drawio`](architecture.drawio) holds all nine. **Edit the spec and re-run the
renderer — never hand-edit the SVG.**

Start with the first (the whole system in one frame), then read the rest as cross-sections:

| # | Diagram | Plane it shows | Primary sources |
|---|---|---|---|
| 0 | [End-to-end lifecycle](end-to-end.md) | **The whole lifecycle in one frame** — all planes fused: build `B1–B5` · request `R1–R7` · observe + a loop-back; start here | all of the below |
| 0·detail | [Detailed data plane](data-plane.md) | **The request spine at wire level** — Entra JWT → Apigee `VerifyJWT` → `ServiceCallout` OBO → Snowflake stub → Cortex Analyst → RLS, with the gateway-identity branch | [`../architecture.md`](../architecture.md) (Identity & OBO), [`../../infra/apigee/README.md`](../../infra/apigee/README.md), [`../decisions.md`](../decisions.md) D3 |
| 1 | [Agent](agent-architecture.md) | **Reasoning plane** — ADK `LlmAgent` ⇄ Gemini loop, Model Armor, the four tools, the shared `agent_kit` transport, Sessions + Memory, PSC-I egress | `../../agent/src/order_triage/*`, `../../lib/`, [`../architecture.md`](../architecture.md) (Agent runtime) |
| 2 | [Knowledge](knowledge-architecture.md) | **Knowledge plane** — ontology · skills · KB authoring + the pure-Python gate → Cloud Storage → Vertex AI RAG Engine corpus → the `search_policies` retrieval tool | `../../knowledge/`, [`../architecture.md`](../architecture.md) (Knowledge/RAG), [`../build-plan.md`](../build-plan.md) M1 |
| 3 | [Security](security-architecture.md) | **Identity / authorization plane** — Entra inbound, Apigee `VerifyJWT`, the OBO (user) vs `<GoogleIDToken>` (gateway) egress split, Snowflake External OAuth + RLS, Secret Manager, private Cloud Run + PSC | [`../architecture.md`](../architecture.md) (Authorization; Identity & OBO), [`../decisions.md`](../decisions.md) D3–D5, [`../adr/0001-managed-obo-and-central-governance.md`](../adr/0001-managed-obo-and-central-governance.md) |
| 4 | [Memory](memory-architecture.md) | **Per-user state plane** — Agent Engine Sessions (short-term) + Memory Bank facts / preferences / summaries scopes, keyed by the Entra `sub` (memory key only) | [`../architecture.md`](../architecture.md) (Memory), `../../agent/CLAUDE.md` |
| 5 | [Observability](observability-architecture.md) | **Control plane** the others emit into — ADK `gen_ai` spans → Cloud Trace (one `traceparent` trace through Apigee), the token metric → Cloud Monitoring, request-response + analytics → BigQuery, dashboards / alerts / SLOs | [`../architecture.md`](../architecture.md) (Observability + evals), [`../decisions.md`](../decisions.md) D4 |
| 6 | [Evaluation](evaluation-architecture.md) | **Quality loop** — the offline CI eval gate that blocks the deploy + the scheduled Cloud Run job that grades sampled live traces via the Gen AI Evaluation Service | [`../architecture.md`](../architecture.md) (Observability + evals), [`../build-plan.md`](../build-plan.md) M6 |
| 7 | [DevOps / CI-CD](devops-architecture.md) | **Delivery plane** — the six-folder mono-repo through path-filtered GitHub Actions + WIF → Terraform apply + post-apply (RAG corpus, Agent Engine PSC-I deploy, Apigee import), Artifact Registry images, the human-gated deploy | [`../architecture.md`](../architecture.md) (CI/CD; Infrastructure), `../../CLAUDE.md` |

## How they relate

These diagrams decompose one system along a shared spine. **Agent** is the reasoning plane (how it
thinks and acts); **Knowledge** is its structural companion — the ontology / skills / KB corpus it
consults and how that compiles into the RAG corpus; **Security** is the identity/authorization plane
wrapped around the reasoning (who may do what, *as whom* — the per-user OBO to Snowflake vs the
gateway-identity calls to SAP/orders is the heart of the design); **Memory** is the per-user state
plane keyed by the *same* Entra subject that drives OBO; **Observability** is the control plane the
runtime planes emit telemetry into; and **Evaluation** closes the loop by grading the runtime's
`gen_ai` traces both offline (the CI gate) and online (the scheduled job), feeding findings back to
the knowledge corpus.

The connective tissue kept identical across the planes: **Vertex AI Agent Engine** (the ADK runtime),
**Gemini 2.5 Flash-Lite**, **Apigee X** (the single egress gateway, `VerifyJWT`), the **`ServiceCallout`
OBO** vs **`<GoogleIDToken>`** egress split, **Snowflake** (Cortex Analyst + RLS, drawn *outside* the
Google Cloud boundary), **Microsoft Entra ID** (the IdP, also outside), and the `gen_ai` telemetry
that Observability and Evaluation share.

## Visual grammar (shared by all nine)

- **Official Google Cloud icons**, laid out **left → right**. Each box is a subsystem; its sub-line
  names the parts (e.g. *Apigee X · single egress · VerifyJWT*).
- **Edges** — **solid dark** = request / data path · **blue dashed** = identity / token / secret ·
  **grey** = supporting (incl. telemetry). Primary steps are numbered (`a/b/c` for a parallel
  fan-out, e.g. the OBO-vs-`<GoogleIDToken>` egress split).
- **Rounded zones** group by trust / responsibility — a solid *Google Cloud · us-central1* boundary,
  dashed sub-zones (*Vertex AI*, *Cloud Run backends*, *Apigee egress*…). **Snowflake and Entra sit
  outside the Google Cloud boundary** (external dependencies).

> Generated, not hand-drawn: each diagram is `<plane>-architecture.svg`, emitted from
> [`specs.json`](specs.json) by the **`architecture-skill`** renderer. The official icon PNGs come
> from the `diagrams` package (base64-embedded so GitHub renders the SVG inline); the `.png`
> fallback needs `rsvg-convert` (`brew install librsvg`). To change a diagram: edit the node / edge
> / group grammar in `specs.json` and re-run the renderer
> (`uv run --with diagrams python <skill>/generate.py specs.json .`). **Never hand-edit the SVG.**
