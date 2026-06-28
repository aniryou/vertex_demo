## DevOps / CI-CD plane

![DevOps / CI-CD plane — GitHub Actions · WIF · Terraform](devops-architecture.svg)


This plane is the **delivery pipeline** for `vertex-demo`: how the six-folder mono-repo becomes a running system on Google Cloud. It zooms in on the build/deploy tributary that the end-to-end hero view shows only as `B1–B5`; it deliberately omits the live request spine (analyst → app → Agent Engine → Apigee → Snowflake/SAP/RAG) and the observability fan — see the end-to-end view for those.

**Legend (icons, left → right):** GitHub mono-repo (`github`) · GitHub Environments (`github`) · GitHub Actions (`ghactions`) · Workload Identity Federation (`gcp_iam`) · Terraform (`terraform`) · Native GCP stack — VPC/PSC (`gcp_vpc`) · Cloud Build (`gcp_build`) · Artifact Registry (`gcp_gcr`) · agent_kit (`python`) · RAG corpus / Agent Engine deploy — Vertex AI (`gcp_vertex`) · Apigee proxy import (`gcp_apigee`) · Entra registrations (`entra`, outside the cloud zone) · Snowflake External OAuth (`snowflake`, outside the cloud zone).
**Edge kinds:** `req` (thick dark = the build/apply data path) · `id` (blue dashed = identity / packaging hand-off) · `sup` (thin grey = post-apply provisioning + supporting).

## How to read it

The solid **Google Cloud · us-central1** boundary holds everything Google-native; GitHub (source + CI) sits to its left, and **Entra** and **Snowflake** sit to its right, outside the cloud — the two non-Google systems the deploy must also register.

1. **1 push** — a commit to the GitHub mono-repo (`knowledge · lib · agent · stubs · infra · app`) triggers **GitHub Actions**. **prod approval** (blue dashed) is the **GitHub Environments** gate: production jobs wait on an environment approval before they run.
2. **2 federate** — the workflow exchanges its OIDC token at **Workload Identity Federation** — keyless, with CEL attribute conditions pinning `repo` / `ref` / `environment` (no long-lived service-account keys).
3. **3 impersonate** — WIF lets the job impersonate a per-workload service account, the identity **Terraform** runs as.
4. **4 apply** — `terraform apply` (providers `hashicorp/google` + `google-beta`; **GCS backend** with native object-generation locking) provisions the **Native GCP stack**: VPC + PSC, per-workload service accounts, buckets, SLOs/dashboards/alerts.
5. **5 build → 6 push** — in parallel, Actions drives **Cloud Build / buildx** to build the three stub images as **`linux/amd64`** (Cloud Run rejects arm64-only) and push them to **Artifact Registry** (on-push scanning, referenced **by digest** into the stack).
6. **7a–7e (post-apply, thin grey)** — five surfaces have **no Terraform resource**; Terraform stands them up with `terraform_data` + local-exec scripts (no drift detection): **7a** the **RAG corpus** (Vertex AI RAG Engine, SDK import), **7b** the **Agent Engine deploy** (with the **PSC interface** so the engine can reach the PSC-only Apigee runtime), **7c** the **Apigee proxy import** (the three proxy bundles), **7d** the **Entra registrations** (agent app + Snowflake scope), and **7e** the **Snowflake External OAuth** integration (`upn → user`). Entra and Snowflake are drawn outside the Google Cloud boundary because they are not Google resources.
7. **extra_packages** (blue dashed) — the shared **`agent_kit`** library ships to **Agent Engine** alongside the agent package (staged as `extra_packages` at deploy time), so the deployed runtime carries the Apigee-egress / JWT-read / RAG helpers.

## Provenance

| Box / flow | Real vertex-demo source |
|---|---|
| Mono-repo six folders | root `CLAUDE.md` (folder table); `docs/architecture.md` "Repository shape" |
| GitHub Actions · WIF · GitHub Environments | `docs/architecture.md` "CI/CD — Workload Identity Federation"; `docs/build-plan.md` M0 + M6 |
| Terraform (google + google-beta, GCS backend) | `docs/architecture.md` "Infrastructure — Terraform"; `infra/CLAUDE.md` |
| Native GCP stack (VPC/PSC, SAs, buckets, SLOs) | `docs/architecture.md` "Infrastructure"; `docs/build-plan.md` M0 |
| Cloud Build · buildx → Artifact Registry (amd64) | `docs/architecture.md` "Packaging — Artifact Registry, amd64"; `docs/build-plan.md` M3 |
| Post-apply surfaces 7a–7e (no TF resource) | `docs/architecture.md` "Infrastructure" (the `terraform_data` + gcloud/SDK escape hatches); `infra/CLAUDE.md` "Escape hatches"; `infra/apigee/README.md` (proxy bundles + PSC); `docs/decisions.md` D3/D5 (Entra + Snowflake External OAuth) |
| Agent Engine deploy with PSC-I | `docs/build-plan.md` M2/M4 (`agent/scripts/deploy_agent_engine.py`; `psc_interface_config`) |
| `agent_kit` ships with the agent package | `lib/README.md` "Packaging"; `agent/CLAUDE.md` "Deploy ships the lib" (`extra_packages`) |
