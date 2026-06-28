# CLAUDE.md — infra/

Terraform orchestrator + the Apigee egress gateway. See [`README.md`](README.md) and the root
[`../CLAUDE.md`](../CLAUDE.md).

> **Status: built.** See [`../docs/build-plan.md`](../docs/build-plan.md) M0 + M4.

## Operating notes

- Reads the root **`.env`** as `../.env` for `TF_VAR_*` and script inputs. Never commit `.env`.
- **Apigee is the centerpiece** (ADR-0001): one proxy per backend.
  - Snowflake proxy: `VerifyJWT` (Entra) → `ServiceCallout` (Entra `jwt-bearer`/`on_behalf_of`,
    `scope=<snowflake-resource>/session:role-any`) → `PopulateCache` (user×resource) →
    `AssignMessage` injects the Snowflake-audienced bearer.
  - SAP/orders proxies: `VerifyJWT` → `<GoogleIDToken>` (proxy SA, `aud` = Cloud Run URL).
  - Governance: `Quota`/`SpikeArrest`, threat protection, `StatisticsCollector` (tool name,
    `actor_id`), trace config, analytics → BigQuery.
- **PSC endpoint attachment** to the **internal-ingress** Cloud Run services — the only path in.
- Middle-tier Entra client secret → **Secret Manager** (container in TF without value; injected
  out-of-band). No secret in TF state.
- **Escape hatches** (`terraform_data` + local-exec, no drift detection): RAG corpus, Agent Engine
  deploy, Apigee proxy bundles, Entra registrations, Snowflake `EXTERNAL_OAUTH (AZURE)` integration.
- Prefer Google-native managed resources; reach for `google-beta` before custom modules.
