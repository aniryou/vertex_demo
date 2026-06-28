# vertex-demo — Architecture Decisions (planning)

Lightweight ADR log for the GCP-native port. Status legend: ✅ decided · 🟡 proposed (awaiting confirmation).
Full context for every option is in [`aws-to-gcp-mapping.md`](aws-to-gcp-mapping.md).

---

## D1 — Agent runtime: **Vertex AI Agent Engine** ✅

Run the ADK agent on **Vertex AI Agent Engine** (managed, sourceless Python deploy) rather than self-hosting on Cloud Run.

**Consequences**
- Dockerfile becomes optional; Sessions / Memory Bank / tracing are turnkey; the arm64→amd64 container constraint is moot on the sourceless path.
- The runtime's principal is the **agent service account**, not the end user — there is **no inbound user-JWT authorizer**. An inbound front door is therefore required to validate the user's JWT (see **D3**).

---

## D2 — Data backend: **Snowflake + Cortex Analyst** ✅ (was BigQuery — reverted 2026-06-27)

Keep **Snowflake** as the warehouse (reverting the earlier BigQuery choice). NL→SQL via **Cortex Analyst** over the existing `semantic_view`; per-user **RLS stays Snowflake-side**, scoped by the user's OBO bearer via **Snowflake External OAuth** (Entra security integration, `upn`→Snowflake user).

**Consequences**
- **Lowest behavioral drift:** the entire bedrock-demo data path (Cortex Analyst + `semantic_view` + External OAuth + RLS) ports almost verbatim; the Snowflake stub becomes a Cloud Run service nearly 1:1.
- **Reverses the D3 / gap-#2 simplification:** Snowflake is not a Google resource, so WIF→native-RLS no longer applies. Per-user access requires an **Entra OBO token** Snowflake trusts → the custom OBO broker (**gap #2**) is back (see **D3** + net-effect).
- Snowflake remains a non-GCP dependency in an otherwise GCP-native stack (accepted).

---

## D3 — Identity / on-behalf-of: **Entra ID + managed Apigee OBO** ✅ (updated 2026-06-27)

With Snowflake as the backend (**D2**), the IdP is **not a free choice**: Snowflake External OAuth trusts Okta / **Entra** / Ping / custom — **not Google** — and Google has no on-behalf-of grant to mint a Snowflake-scoped user token. So **Entra is required**, and the **all-Google Identity Platform option is off the table** for the impersonation path. WIF is no longer the data-path mechanism (it federates *into* Google); it may still be used for **CI** (GitHub→GCP).

Per the user's "prefer managed services, less custom code" driver, the OBO exchange is **not** a self-hosted broker — it is a **managed Apigee policy**. **Apigee is the single egress gateway (see D4)**; on the Snowflake target it runs the exchange as config:

**Mechanism (managed):** user signs in via Entra → app forwards the user token → the agent forwards it to **Apigee** as the bearer (zero token code in the agent/tools) → Apigee `VerifyJWT` → `ServiceCallout` performs the RFC 8693 / `jwt-bearer` `on_behalf_of` exchange **against Entra** (`scope=<snowflake-resource>/session:role-any`) → `PopulateCache` (user×resource) → `AssignMessage` injects the Snowflake-audienced bearer → Cloud Run Snowflake stub forwards it (`X-Snowflake-Authorization-Token-Type: OAUTH`) → Snowflake maps `upn`→user → **RLS**. This is the 1:1 analog of AgentCore Gateway's `TOKEN_EXCHANGE`, but on a managed host.

**Consequences**
- **Gap #2 (OBO → warehouse RLS) → SIMPLIFIED:** a managed Apigee `ServiceCallout` policy (config), not a self-hosted Cloud Run broker. Apigee is a managed *host*; the OBO step is an authored policy (Apigee's turnkey OAuth policies cover client-credentials, not `jwt-bearer on_behalf_of`), so "managed platform, custom-ish config" — far less to own than a bespoke broker.
- Middle-tier Entra client secret in **Secret Manager** (out of TF state). Keep **"no bearer ⇒ hard 401."**
- Preserves the two-user OBO→RLS demo and `actor_id` partitioning (off the Entra `sub`) verbatim.
- Inbound user JWT is validated **at Apigee on egress** (where the token is consumed); the agent decodes `sub` as a memory key only, never for authz (Agent Engine has no inbound authorizer — **D1**).

---

## D4 — Governance & authz: **Apigee = single egress gateway; authz delegated to Snowflake RLS** ✅ (updated 2026-06-27)

Per the user's "centralize governance/observability" + "delegate permissioning to the target" drivers: route **every** tool call through **one managed control plane — Apigee X** (the AgentCore-Gateway analog) — and let the **target system** be the authorization authority. There is **no** separate policy engine (no Cedar / OPA / IAM-Conditions PDP).

**Per-target credentialing inside Apigee:** Snowflake = OBO (D3, per-user); SAP/order-actions = the gateway's own identity (**D5**). **Backends are private** (Cloud Run internal ingress, reachable only via Apigee's **PSC** attachment) — no direct agent→backend path, so governance cannot be bypassed.

**Authorization model:** fine-grained per-user **data** authz lives entirely in **Snowflake RLS/RBAC**. Apigee adds only **coarse, central** guards: `VerifyJWT` (authn; invalid/missing user ⇒ 401) and a fixed tool surface (an unregistered tool can't be called).

**Governance + observability (one plane):** `Quota`/`SpikeArrest` per user+tool, threat protection, mediation, the committed `openapi.json` as the proxy contract; **Apigee Analytics** with custom dimensions (tool name, `actor_id`) + BigQuery export; **distributed tracing → Cloud Trace** (Apigee propagates `traceparent`, so ADK `gen_ai` spans + Apigee + backend form one trace); metrics → **Cloud Monitoring** (`apigee.googleapis.com`).

**Consequences**
- **The Cedar/authz gap → CLOSED by delegation.** Justified: the AWS Cedar policy was already near-trivial (`principal.hasTag("scp")` = any signed-in user + 3 flat per-tool permits, no ABAC) — nothing real is lost.
- **New managed dependency: Apigee X** (heavier/billable, but exactly the centralization the user asked for; matches "prefer managed").
- Revisit a per-user-per-tool PDP only if a future requirement needs per-user gating on the *agent-identity* targets (e.g., only managers may `flag_order`) — and even then prefer pushing it into the target's roles.

---

## D5 — SAP / order-actions identity: **agent (gateway) identity, via Apigee** ✅ (2026-06-27)

SAP and order-actions are called on the **agent/gateway's own identity**, not per-user — matching bedrock-demo (where they used the Gateway's role via SigV4, not the literal agent; SAP is a deferred dummy stub with no per-user RBAC).

**Mechanism:** Apigee `VerifyJWT` (coarse "valid signed-in user") → `<GoogleIDToken>` mints a Google ID token from the **Apigee proxy service account** (audience = the Cloud Run URL) → private Cloud Run stub. No OBO, no per-user RBAC — business logic only.

**Consequences**
- Preserves the demo's **two-egress split** (Snowflake = user/OBO; SAP/orders = gateway identity).
- Per-user SAP propagation (BTP destination + OAuth SAML Bearer + IAS-trusting-Entra) was considered and **rejected** for the demo — complex, deferred in AWS, and at odds with "simplify."

---

## Rejected options (do not re-litigate)

- **ADK / Agent Engine "managed tool auth"** — it is *interactive 3-legged consent* (redirects the user to a consent screen), wrong for a headless agent where the user already signed in via Entra.
- **Integration Connectors Snowflake connector** — username+password, a *single shared credential* → breaks per-user Snowflake RLS.
- **Token passthrough** (forward the user's login token straight to Snowflake) — the inbound `aud=api://agent-app` ≠ Snowflake's required audience; would require coupling sign-in to the Snowflake scope and loses OBO audience-narrowing.
- **Self-hosted OBO broker** (Cloud Run mediator / OPA/Cedar PDP) — custom code / maintenance burden; superseded by managed Apigee (D3/D4).

---

## Net effect on the analysis gaps

The managed + delegate-to-target + centralized-governance shape resolves the two hardest gaps:

- **Gap #2 (OBO → warehouse RLS, "highest risk"): SIMPLIFIED** → a managed Apigee `ServiceCallout` policy (config), not a self-hosted broker (**D3**).
- **Gap (Cedar authz): CLOSED by delegation** → all per-user data authz in Snowflake RLS; Apigee provides only coarse central governance, no PDP (**D4**).
- **Inbound CUSTOM_JWT gap: met** by Apigee `VerifyJWT` at the egress plane.

**New managed dependency:** Apigee X (OBO + the central governance/observability plane). Integration Connectors deliberately not adopted.

**Remaining real work:** the Apigee proxies (OBO + Google-ID-token + PSC + analytics), the Snowflake stub → Cloud Run port (low drift), and the standard ADK / Agent Engine / RAG Engine / Model Armor build. Gaps unchanged by these decisions: log PII pre-write masking, online-eval parented-to-span, and render-time actor resolution (all tracked in the mapping doc).
