# infra/apigee/ — central governance plane (Apigee, OBO)

Apigee X is the **single governed egress gateway** (the AgentCore-Gateway analog). This folder
holds the three proxy bundles (one per backend) and the in-VPC tester. Resources were created via
`gcloud`/REST against the **60-day Evaluation org** ($0); **TODO: codify in Terraform**
(`google_apigee_*`, `google_compute_*`).

The two egress identities both flow through one plane:
- **Snowflake = user identity (OBO).** `vd-snowflake-obo` runs the Entra on-behalf-of exchange so
  Snowflake RLS sees the signed-in user.
- **SAP / order-actions = gateway identity.** `vd-sap-gw` / `vd-orders-gw` call IAM-gated Cloud Run
  on the proxy SA via `<GoogleIDToken>` (no OBO, no per-user RBAC).

> **Status: ALL THREE proxies VALIDATED end-to-end (2026-06-27).**
> - **OBO:** user token → tester → Apigee `VerifyJWT` → `ServiceCallout` (Entra on-behalf-of) →
>   inject Snowflake-scoped bearer → snowflake stub → Cortex Analyst → Snowflake **RLS = 12 rows**.
> - **Gateway:** user token → tester → Apigee `VerifyJWT` → strip user token → `<GoogleIDToken>`
>   (proxy SA) → IAM-gated SAP/orders stub → business logic (C-002 `on_hold`; O-1003 OPEN flagged;
>   O-1001 SHIPPED refused). A forged user token **hard-401s** at `VerifyJWT` (never reaches a backend).
>
> In every case the caller sends only the *user* token; Apigee swaps in the correct egress identity.

## What exists on `YOUR_GCP_PROJECT_ID`

| Resource | Value |
|---|---|
| Apigee org | `YOUR_GCP_PROJECT_ID` — `billingType: EVALUATION` ($0), env `eval`, envgroup `eval-group` |
| Instance | `eval-instance` (us-central1), **PSC-only** (`serviceAttachment …/apigee-us-central1-43jq`, no public host) |
| Envgroup hostname | `YOUR_GCP_PROJECT_ID.dns-replaceme.example.com` (placeholder — used as the `Host` header) |
| Network | VPC `vd-net` / subnet `vd-subnet` (10.10.0.0/24) |
| PSC endpoint | forwarding rule `vd-apigee-psc` → IP **10.10.0.2** (reach Apigee from inside `vd-net`) |
| KVM | `vd-entra` (encrypted, env-scoped) — entry `entra_client_secret` |
| Proxy (OBO) | `vd-snowflake-obo` (basepath `/snowflake`) → snowflake stub — **user** identity |
| Proxy (gateway) | `vd-sap-gw` (basepath `/sap`) → SAP stub — **gateway** identity (`<GoogleIDToken>`) |
| Proxy (gateway) | `vd-orders-gw` (basepath `/order-actions`) → order-actions stub — **gateway** identity |
| Deployment SA | `vd-apigee-proxy@…` attached to all 3 proxy revisions; has `run.invoker` on the stubs. The Apigee service agent (`service-<projnum>@gcp-sa-apigee…`) has `roles/iam.serviceAccountTokenCreator` on it (so the runtime can mint `<GoogleIDToken>`s as it). |
| Tester | `vd-apigee-tester` (Cloud Run, **Direct VPC egress** into `vd-net`, IAM-gated; `/test-snowflake` + generic `/relay`) |

## The OBO proxy (`vd-snowflake-obo/apiproxy/`)

Request PreFlow: `EV-ExtractUserToken` (bearer from `Authorization`) → `VerifyJWT-User`
(Entra v1: iss `sts.windows.net/<tenant>/`, aud = agent app, JWKS from Entra) → `KVO-GetSecret`
(client secret from KVM) → `SC-OBO` (POST Entra token endpoint: `grant_type=jwt-bearer`,
`requested_token_use=on_behalf_of`, `scope=api://<resource>/session:role-any`) →
`EV-OBOToken` (extract `access_token`) → `AM-SetBearer` (replace `Authorization` with the
Snowflake-scoped token). Target = the public, app-enforced Cloud Run snowflake stub.

## The gateway-identity proxies (`vd-sap-gw/`, `vd-orders-gw/`)

Same bundle shape **minus** the OBO ServiceCallout. Request PreFlow: `EV-ExtractUserToken` →
`VerifyJWT-User` (coarse gate — same Entra config as the OBO proxy) → `AM-StripUserAuth` (remove the
inbound user token; it must not reach the backend). The TargetEndpoint carries
`<Authentication><GoogleIDToken><Audience>` = the Cloud Run service URL, so Apigee mints a Google
OIDC ID token **as the deployment SA** and sets it as the bearer; the IAM-gated stub validates it via
Cloud Run IAM. `proxy.pathsuffix` is appended to the target URL, so the basepath is just a
discriminator: `/sap` + `/credit-status/C-002`, `/order-actions` + `/orders/O-1003/flag`.

**One-time setup for `<GoogleIDToken>`:** deploy each revision **with** `?serviceAccount=vd-apigee-proxy@…`,
and grant the **Apigee service agent** `roles/iam.serviceAccountTokenCreator` **on that SA** (else the
runtime returns `GoogleTokenGenerationFailure`). The SA needs `run.invoker` on the target services.

## Deploy / redeploy a proxy

The committed bundles use `__PLACEHOLDER__` tokens (`__ENTRA_TENANT_ID__`, `__ENTRA_AGENT_APP_ID__`,
`__ENTRA_SNOWFLAKE_APP_ID__`, `__SAP_STUB_URL__`, `__ORDERS_STUB_URL__`, `__SNOWFLAKE_STUB_URL__`) so
nothing environment-specific is committed. **Substitute them from env before importing** (e.g.
`envsubst` over the bundle, or `sed`), sourcing the values from `.env` / GitHub Variables. Then:

```bash
TOK=$(gcloud auth application-default print-access-token); ORG="${GCP_PROJECT_ID:?}"
NAME=vd-sap-gw   # or vd-orders-gw / vd-snowflake-obo
SA=vd-apigee-proxy@$ORG.iam.gserviceaccount.com
python3 -c "import shutil;shutil.make_archive('/tmp/'+'$NAME','zip','infra/apigee/$NAME')"
REV=$(curl -s -F "file=@/tmp/$NAME.zip" -X POST -H "Authorization: Bearer $TOK" \
  "https://apigee.googleapis.com/v1/organizations/$ORG/apis?action=import&name=$NAME" | python3 -c "import sys,json;print(json.load(sys.stdin)['revision'])")
# OBO proxy: drop &serviceAccount=… (it injects a user token, not a gateway identity)
curl -X POST -H "Authorization: Bearer $TOK" \
  "https://apigee.googleapis.com/v1/organizations/$ORG/environments/eval/apis/$NAME/revisions/$REV/deployments?override=true&serviceAccount=$SA"
```

## Test (from outside the VPC, via the in-VPC tester)

The tester relays into the PSC-only runtime (sets the envgroup `Host`, skips eval TLS). It exposes
`/test-snowflake` (OBO) and a generic `/relay` ({user_token, path, method?, body?}) for the gateway
proxies. Validators (read config from the root `.env`, print claims only):
- `infra/scripts/validate_obo_snowflake.py` — direct (non-Apigee) OBO → Snowflake → RLS.
- `infra/scripts/validate_gateway_proxies.py` — SAP + order-actions **through Apigee** (happy paths +
  forged-token 401). Run: `uv run --with google-auth --with requests python infra/scripts/validate_gateway_proxies.py`.

## Remaining

- **Wire the agent**: point the ADK `OpenAPIToolset` at the Apigee hostname; the agent forwards the
  user token (Agent Engine → Apigee needs VPC egress to the PSC endpoint, or a real hostname+cert).
- **Terraform**: codify the Apigee org/env/instance/proxies + VPC/PSC + KVM + the IAM grants.
  Currently `gcloud`/REST.
- **Governance polish**: `Quota`/`SpikeArrest`/`StatisticsCollector` (tool, actor_id) + analytics→BigQuery.
- The `vd-apigee-tester` is a throwaway validation aid — delete when done.
