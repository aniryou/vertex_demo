# infra/

The **Terraform orchestrator** (google + google-beta), and the home of the **Apigee egress
gateway** — the single governed plane for every tool call. Ported from
[`../../bedrock-demo/infra`](../../bedrock-demo/infra) (AWS provider → Google provider).

> **Status: scaffold** — not yet implemented. See [`../docs/build-plan.md`](../docs/build-plan.md)
> M0 + M4.

## Role

Provisions the live GCP stack from the agent + stubs + knowledge artifacts: Agent Engine, Memory
Bank, RAG corpus, Model Armor, the Cloud Run stubs, **Apigee X** (OBO + governance + observability),
IAM, secrets, registry/buckets, and CI federation.

## GCP stack

| Concern | Binding |
|---|---|
| IaC + state | Terraform `hashicorp/google` + `google-beta`; **GCS** backend (native locking) |
| **Gateway** | **Apigee X** + proxies: Snowflake (OBO `ServiceCallout`), SAP/orders (`<GoogleIDToken>`); **PSC** to private Cloud Run |
| Agent | Agent Engine deploy, Memory Bank, RAG corpus (SDK/local-exec), Model Armor template |
| Compute | Cloud Run services; per-workload service accounts + IAM (`run.invoker`, `aiplatform.user`) |
| Secrets | Secret Manager (Entra middle-tier secret, Snowflake creds) — created without value, injected out-of-band |
| Registry/storage | Artifact Registry + Cloud Storage |
| CI | Workload Identity Federation (keyless GitHub → GCP) |

## Notes

- Some agent surfaces have **no Terraform resource** (RAG corpus, Agent Engine deploy, Apigee proxy
  bundles, Entra registrations) — provision via `terraform_data` + `gcloud`/SDK local-exec (no drift
  detection). Keep `time_sleep` for IAM/propagation races.
- A **separate Entra stack** (`azuread` provider) holds the app registrations.

## Planned layout

```text
infra/
├── terraform/   # apigee.tf, runtime.tf, memory.tf, rag.tf, guardrail.tf, cloud_run.tf, iam.tf, ...
├── bootstrap/   # GCS state bucket, Artifact Registry, WIF (M0)
├── entra/       # azuread app registrations (agent app + Snowflake resource/scope)
└── scripts/     # ingest, snowflake bootstrap, status smoke test
```
