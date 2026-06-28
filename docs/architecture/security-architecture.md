## Security plane — Entra OBO · Apigee VerifyJWT · Snowflake RLS

![Security plane — Entra OBO · Apigee VerifyJWT · Snowflake RLS](security-architecture.svg)


This plane is a focused zoom-in on **how identity and authorization flow through `vertex-demo`**: where the user is authenticated, who the runtime acts as, the one coarse central gate, and the two-egress identity split that ends in per-user Snowflake RLS. It deliberately omits the build/deploy tributary, the RAG knowledge path, and the full observability fan-out — see the **end-to-end** view for those.

**Legend** (icons left → right): **Microsoft Entra ID** (IdP + OBO, outside the cloud zone) · **Analyst** (signed-in user) · **Cloud Run app** (FastAPI Entra sign-in) · **Agent Engine** (Vertex AI, service-account principal) · **Apigee X** (single egress, VerifyJWT) · **Model Armor** + **Gemini 2.5** + **Memory Bank** (the screened model path) · **Secret Manager** (Apigee KVM, Entra secret) · **Cloud Run snowflake** / **Cloud Run SAP+orders** stubs (private, PSC-only) · **VPC vd-net** (PSC endpoint + Agent Engine PSC-I) · **Snowflake** (Cortex Analyst, per-user RLS, outside the cloud zone). Edge kinds: **req** = thick dark request/data path · **id** = blue-dashed identity/token/secret · **sup** = thin grey supporting/screening.

## How to read it

1. **Sign-in (id).** The analyst signs in via **Microsoft Entra ID**; the **Cloud Run app** completes the Entra sign-in and holds the user's JWT. Entra is the IdP because Snowflake External OAuth trusts Entra (not Google), and Google has no on-behalf-of grant that can mint a Snowflake-scoped user token.
2. **Triage (req).** The analyst asks the app to triage an order.
3. **User JWT (id).** The app streams the request to **Agent Engine** and forwards the inbound Entra user JWT. Agent Engine runs as **its own service-account principal** — there is **no inbound user-JWT authorizer** at the runtime; the JWT is just carried, validated later where it is consumed.
4. **Bearer (id).** The agent forwards the user JWT to **Apigee X** as the bearer. The agent and stubs hold **zero token code**. Apigee runs **VerifyJWT** — the single coarse central gate (authn only). **No bearer ⇒ hard 401**, before any backend is reached.
   - *(supporting)* On the model path, **Model Armor** screens prompt-injection/jailbreak on the **Gemini 2.5** model IO; **Memory Bank** partitions long-term memory by the Entra `sub` — used **only** as a memory key, **never** as an authorization input.
   - *(id)* Apigee pulls the middle-tier **Entra client secret** from **Secret Manager / Apigee KVM** for the OBO exchange (out of Terraform state).
5. **The two-egress identity split** — Apigee brokers a different identity per target:
   - **5a — user authority (OBO).** For Snowflake, a `ServiceCallout` runs the Entra `jwt-bearer` / `on_behalf_of` exchange and injects a Snowflake-scoped bearer, forwarded by the **Cloud Run snowflake** stub (`X-Snowflake-Authorization-Token-Type: OAUTH`).
   - **5b — gateway authority.** For SAP/orders, `GoogleIDToken` mints a Google OIDC ID token from the **Apigee proxy service account** (audience = the Cloud Run URL) to reach the IAM-gated **Cloud Run SAP+orders** stub — business logic only, no per-user RBAC.
6. **RLS (req).** The Snowflake stub's OAUTH bearer reaches **Snowflake**, which maps `upn` → user and applies **per-user RLS** via External OAuth. This is where **fine-grained authorization lives** — delegated entirely to the system of record. There is **no Cedar/OPA/IAM-Conditions PDP**; Apigee adds only the coarse `VerifyJWT` gate plus a fixed tool surface.
   - *(supporting)* Both stubs are **private** (internal ingress) and reachable **only** through Apigee's **PSC** attachment on **VPC vd-net** (Agent Engine reaches the PSC-only runtime over its PSC interface) — there is no direct agent→backend bypass path.

## Provenance

| Box / edge | Real vertex-demo source |
|---|---|
| Microsoft Entra ID (IdP + OBO) | `docs/architecture.md` §Identity & OBO; `docs/decisions.md` D3; `docs/adr/0001` |
| Cloud Run app · Entra sign-in | `app/CLAUDE.md`; `docs/build-plan.md` M5 |
| Agent Engine · SA principal, forwards JWT, no inbound authorizer | `docs/architecture.md` §Agent runtime; `docs/decisions.md` D1; `agent/CLAUDE.md` ("Zero token code") |
| Apigee X · single egress · VerifyJWT (5a OBO / 5b GoogleIDToken) | `infra/apigee/README.md`; `docs/decisions.md` D4/D5; `docs/adr/0001` §Decision 1–3; `infra/CLAUDE.md` |
| Cloud Run snowflake stub (OAUTH bearer, "no bearer ⇒ 401") | `docs/architecture.md` §Tool backends; `infra/apigee/README.md` §The OBO proxy |
| Cloud Run SAP+orders stub (IAM-gated, gateway identity) | `docs/decisions.md` D5; `infra/apigee/README.md` §gateway-identity proxies |
| Secret Manager / Apigee KVM · Entra client secret | `docs/architecture.md` §Identity & OBO; `infra/apigee/README.md` (KVM `vd-entra`); `infra/CLAUDE.md` |
| Model Armor screens Gemini model path | `docs/architecture.md` §Guardrails |
| Memory Bank · `sub` = memory key, never authz | `docs/architecture.md` §Memory; root `CLAUDE.md` invariants |
| Snowflake · Cortex Analyst · per-user RLS | `docs/architecture.md` §Data backend; `docs/decisions.md` D2 |
| VPC vd-net · PSC endpoint + PSC-I | `infra/apigee/README.md` (`vd-net`, `vd-apigee-psc` → 10.10.0.2); `agent/src/order_triage/config.py` (`APIGEE_BASE`) |
| Authorization delegated, no PDP; coarse `VerifyJWT` only | `docs/architecture.md` §Authorization; `docs/decisions.md` D4; `docs/adr/0001` §Decision 4 |
