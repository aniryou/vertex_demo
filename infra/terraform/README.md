# infra/terraform/ — main stack (GCS remote state)

The GCS-backed Terraform root (vs [`../bootstrap/`](../bootstrap/), which uses **local** state to create
the `…-vertex-demo-tfstate` bucket first). This root **adopts** the resources that were brought up
out-of-band (gcloud/REST) during the live build, so they are managed declaratively going forward.

```bash
export GOOGLE_APPLICATION_CREDENTIALS="$HOME/.config/gcloud/application_default_credentials.json"
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform plan    # steady state ⇒ "No changes."
```

## Codified here (Phase 1 — network + session IAM)

| File | Resources |
|---|---|
| `network.tf` | VPC `vd-net`; subnets `vd-subnet` (10.10.0.0/24), `vd-ae-subnet` (10.10.1.0/28); the Apigee **PSC consumer endpoint** (address `vd-apigee-psc-ip` = 10.10.0.2 + forwarding rule `vd-apigee-psc` → Apigee service attachment); the **network attachment** `vd-ae-psc-na` for the Agent Engine PSC interface |
| `iam.tf` | custom role `vdAgentEnginePscI`; Vertex AI service-agent grants (`networkUser`, `networkAdmin`, the custom role) for PSC-I; Apigee service-agent `tokenCreator` on `vd-apigee-proxy` (gateway `<GoogleIDToken>`); `vd-apigee-proxy` `run.invoker` on the 3 stubs + tester |
| `secrets.tf` | Secret Manager **container** `snowflake-config` (value injected out-of-band) + `secretAccessor` for `vd-stub-snowflake` |

All adopted with **import blocks** → `Plan: N to import, 0 to add/change/destroy`. The blocks were
then removed (state holds them); `plan` now reports no changes. 17 resources managed.

## How resources were adopted (and how to add more)

1. Write the resource to match live (`gcloud … describe` for exact attributes).
2. Add a one-time `import` block: `import { to = <addr>  id = "<gcloud id>" }`.
3. `terraform plan` — confirm it reports **import, 0 to destroy** (tune config until clean).
4. `terraform apply`, then delete the `import` block.

## Not yet codified (deferred / escape-hatched)

- **Cloud Run services** `vd-{sap,orders,snowflake}` + throwaway `vd-apigee-tester`
  (`google_cloud_run_v2_service`: ingress, env, Direct VPC egress, `--no-invoker-iam-check`). The
  invoker IAM **is** codified above; the services themselves are next. Lower priority — they already
  have a deploy script (`stubs/deploy.sh`), and TF would need `ignore_changes` on the image to avoid
  fighting that script. Build/deploy stays `stubs/deploy.sh`.
- **Apigee** org/env/envgroup/instance/KVM (`google_apigee_*`) — importable; the **proxy bundles**
  (`infra/apigee/*/apiproxy/`) remain an escape hatch (XML imported via the REST API, see `infra/apigee/README.md`).
- **RAG corpus** and **Agent Engine** stay escape hatches (`infra/scripts/rag_corpus.py`,
  `agent/scripts/deploy_agent_engine.py`) — no first-class TF resources.
- **Bootstrap-owned** (in `../bootstrap/`, not here): enabled APIs, GCS buckets, Artifact Registry, service accounts.
