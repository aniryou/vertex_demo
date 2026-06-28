# infra/

The **Terraform orchestrator** (google + google-beta), and the home of the **Apigee egress
gateway** — the single governed plane for every tool call.

> **Status: built** (M0 + M4). See [`../docs/build-plan.md`](../docs/build-plan.md).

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

## Layout

```text
infra/
├── terraform/   # network.tf, iam.tf, secrets.tf (+ outputs/variables/versions); GCS backend
├── bootstrap/   # GCS state bucket, Artifact Registry, GCS buckets, service accounts, WIF (M0)
├── apigee/      # the egress-gateway proxy bundles (Snowflake OBO, SAP/orders) + an in-VPC tester
└── scripts/     # rag_corpus, validate_obo_snowflake, validate_gateway_proxies
```
