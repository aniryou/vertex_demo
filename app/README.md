# app/

The demo driver: a thin FastAPI client that signs the user in via **Entra**, forwards their JWT to
the deployed agent, and streams the triage result to the browser. Ported from
[`../../bedrock-demo/app`](../../bedrock-demo/app).

> **Status: scaffold** — not yet implemented. See [`../docs/build-plan.md`](../docs/build-plan.md) M5.

## Role

Holds **no agent logic**. Authenticates the end user (Entra OAuth2 auth-code), mints/reuses a
session id, invokes the Agent Engine streaming endpoint with the user JWT as the bearer, and
re-emits a `delta`/`step`/`done`/`error` NDJSON envelope to the browser. The **two-user demo**
driver (User A vs User B).

## GCP stack

| Concern | Binding |
|---|---|
| Hosting | Cloud Run (public HTTPS FastAPI) + Artifact Registry + Cloud Build |
| Invoke | Agent Engine `streamQuery` (resource name from a Terraform output) |
| Sign-in | Entra OAuth2 auth-code; Entra client secret in Secret Manager |
| Sessions | managed Agent Engine Sessions (no custom session header) |

## The acceptance test

User A and User B both ask *"Triage order O-1003."* Snowflake RLS admits A and denies B on the
**order read** (per-user OBO reached Snowflake), while *"What tier is customer C-001?"* (agent
identity) succeeds for both — the split is driven by the ontology + OBO, not app code.
