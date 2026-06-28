# ADR 0001 — Managed OBO + central governance via Apigee; authz delegated to the target

- **Status:** Accepted (2026-06-27)
- **Context scope:** `vertex-demo` identity, on-behalf-of, authorization, governance, observability
- **GCP peer of:** `bedrock-demo/infra/docs/adr/0001-user-impersonation-obo.md`
- **Supersedes:** the earlier "self-hosted OBO broker" + "coarse Apigee + IAM Conditions PDP" direction

## Context

`vertex-demo` ports the AWS `bedrock-demo` order-triage agent to a GCP-native stack
(Vertex AI Agent Engine + ADK + Gemini; Snowflake + Cortex Analyst; Entra IdP). The agent
must call back-office tools **on behalf of the signed-in user** so the target system's own
RBAC/RLS decides what the user may see/do.

The design is constrained by three user drivers:
1. **Prefer managed services, minimize custom code** (custom code = maintenance burden).
2. **Delegate permissioning to the target system** (Snowflake/SAP) so the authz model is simplified.
3. **Centralize governance and observability** — every agent→backend call passes through one
   managed control plane; no tool calls a backend directly.

How the AWS demo works (ground truth): the agent forwards the inbound Entra user JWT to a
**managed AgentCore Gateway**; the Gateway brokers OBO per target (Snowflake = Entra
`TOKEN_EXCHANGE`; SAP/orders = the Gateway's own role via SigV4), enforces a Cedar policy, and
is the single point of egress telemetry. The agent and stubs carry **zero token code**. Crucially,
the Cedar policy is **near-trivial** — guard `principal.hasTag("scp")` (any authenticated Entra
user) plus three flat per-tool permits, **no ABAC** — so all real per-user authorization already
lives in Snowflake RLS.

## Decision

**Apigee X is the single managed egress gateway** — the GCP analog of the AgentCore Gateway.
Every tool call routes through it; authorization is delegated to the target.

1. **Tool layer:** the agent uses ADK in-process `OpenAPIToolset`; **all** tool base URLs point at
   Apigee proxies. The agent forwards the inbound Entra user JWT as the bearer and contains **no
   token code** (same property as bedrock-demo).
2. **Snowflake target — per-user OBO (managed):** Apigee `VerifyJWT` (Entra) → `ServiceCallout`
   running the Entra `jwt-bearer` / `on_behalf_of` exchange (`assertion=<user token>`,
   `scope=<snowflake-resource>/session:role-any`) → `PopulateCache` (key = user×resource) →
   `AssignMessage` injects the Snowflake-audienced bearer → Cloud Run Snowflake stub forwards it
   (`X-Snowflake-Authorization-Token-Type: OAUTH`) → Snowflake maps `upn`→user → **RLS**. The OBO
   exchange is **managed policy config**, not a self-hosted broker.
3. **SAP + order-actions targets — agent/gateway identity:** Apigee `VerifyJWT` (coarse) →
   `<GoogleIDToken>` mints a Google ID token from the **Apigee proxy service account**
   (audience = Cloud Run URL) → private Cloud Run stub. No per-user RBAC (business logic only) —
   the faithful analog of the AWS Gateway calling these with its own role.
4. **Authorization is delegated.** No Cedar / OPA / IAM-Conditions PDP. Snowflake RLS/RBAC is the
   single authority for per-user *data* access. Apigee provides only **coarse central guards**:
   `VerifyJWT` (authn; invalid/missing user ⇒ 401) and a fixed tool surface.
5. **Backends are private; Apigee is the only door.** Cloud Run stubs run with **internal ingress**,
   reachable solely via Apigee's **PSC endpoint attachment** — there is no bypass path.
6. **Governance (one plane):** `Quota`/`SpikeArrest` per user+tool, threat protection, mediation,
   the committed `openapi.json` per backend as the proxy contract; Entra middle-tier client secret
   in **Secret Manager** (out of TF state).
7. **Observability (one pane):** Apigee Analytics with custom dimensions (tool name, `actor_id`) +
   BigQuery export; distributed tracing → **Cloud Trace** (Apigee propagates `traceparent`, so ADK
   `gen_ai` spans + Apigee + backend form one end-to-end trace); metrics → **Cloud Monitoring**.
8. **Inbound:** the `app` signs the user in (Entra) and forwards the JWT to the agent; the
   security-relevant validation is at Apigee on egress. *(Optionally front the agent runtime with
   Apigee inbound for full centralization — deferred; not needed for the demo.)*

## Alternatives considered and rejected

- **ADK / Agent Engine "managed tool auth"** — it is *interactive 3-legged consent* (redirects the
  user to a consent screen), wrong for a headless agent where the user already authenticated.
  ([adk.dev/tools-custom/authentication](https://adk.dev/tools-custom/authentication/))
- **Integration Connectors' Snowflake connector** — username+password, a single shared credential →
  breaks per-user Snowflake RLS.
  ([Integration Connectors Snowflake](https://docs.cloud.google.com/integration-connectors/docs/connectors/snowflake/configure))
- **Token passthrough** — the inbound `aud=api://agent-app` ≠ Snowflake's required audience
  ([Snowflake OAuth/Azure](https://docs.snowflake.com/en/user-guide/oauth-azure)); would couple
  sign-in to the Snowflake scope and lose OBO audience-narrowing.
- **Self-hosted OBO broker / OPA / Cedar PDP** — custom code + a maintenance burden; superseded by
  managed Apigee. (Apigee can run the OBO exchange and authenticate to private Cloud Run backends:
  [Apigee third-party OAuth](https://docs.apigee.com/api-platform/security/oauth/use-third-party-oauth-system),
  [Apigee Google authentication](https://cloud.google.com/apigee/docs/api-platform/security/google-auth/overview).)

## Consequences

- **Positive:** one control plane for authz/governance/observability; agent and stubs carry zero
  token code; per-user authz simplified to "the target decides"; no bespoke broker or PDP to own;
  backends are unreachable except through the governed plane; end-to-end correlated traces.
- **Negative / accepted:** **Apigee X** is a heavier, billable dependency, and the OBO step is an
  authored `ServiceCallout` policy (config, not zero). All tool traffic now depends on Apigee.
- **Honest limits:** delegating authz means no separately-auditable per-user-per-tool allow/deny
  before egress — acceptable here because the AWS Cedar policy never did per-user tool
  differentiation, and the only per-user decision that matters (order data visibility) is enforced
  by Snowflake RLS. Per-user **SAP** authorization is **not** implemented (deferred, as in AWS).

## Prerequisites / follow-ups

- Entra: register a **Snowflake resource/scope** so OBO has a downstream audience
  (`external_oauth_audience_list`); the agent app registration + `access_as_user` scope carry over.
- Snowflake: `EXTERNAL_OAUTH (AZURE)` security integration mapping `upn`→Snowflake user; keep
  **"no bearer ⇒ 401"** in the stub.
- ADK: ensure the tool call emits/propagates W3C `traceparent` into Apigee for end-to-end tracing.

## Verification

The **two-user demo** is the acceptance test: User A and User B both ask "Triage order O-1003" —
Snowflake RLS admits A and denies B on the order read (per-user OBO reached Snowflake), while a
customer/credit read (agent identity) succeeds for both. A request with **no / invalid bearer**
hard-401s at Apigee. A direct call to a Cloud Run stub (bypassing Apigee) is refused (private
ingress / PSC-only). Every tool call appears in Apigee Analytics with tool-name + actor dimensions,
and one Cloud Trace spans ADK reasoning → Apigee → backend. The agent process holds no
Entra/Snowflake client secret.
