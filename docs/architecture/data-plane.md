
![Detailed data plane — OBO → Snowflake RLS](data-plane-architecture.svg)

This plane is a wire-level zoom on a single tool call: how the signed-in analyst's identity travels — as a per-user **on-behalf-of (OBO)** token brokered inside one Apigee X gateway — all the way down to **Snowflake row-level security**. It is a focused detail of the end-to-end view: the build/deploy and observe tributaries, RAG policy lookup, and Memory Bank are omitted here and live in the end-to-end frame.

**Legend** — icons L→R: **Analyst** (user) · **Cloud Run app** (Entra sign-in driver) · **Agent Engine** (ADK runtime) + **agent_kit** (egress client) · **VPC vd-net** (PSC reachability) · **Apigee X** (single egress) · **Secret Manager** (Apigee KVM) · three **Cloud Run** stubs (snowflake / SAP / orders) · **Microsoft Entra ID** and **Snowflake**, both *outside* the Google Cloud boundary. Edge kinds: **req** (thick dark = request/data) · **id** (blue dashed = identity/token/secret) · **sup** (thin grey = supporting/reachability).

## How to read it
1. **1 sign-in** (id) — the analyst authenticates through **Microsoft Entra ID**; the Cloud Run app receives the user's Entra JWT.
2. **2 triage** (req) — the analyst asks the app to triage an order.
3. **3 stream + JWT** (req) — the app streams to **Agent Engine** and forwards the user JWT; the agent holds *zero token code*.
4. **4 tool call + bearer** (req) — the agent (via the `agent_kit` egress helper) calls **Apigee X**, presenting the user JWT as the bearer. Apigee runs `VerifyJWT` (coarse authn; invalid/missing user ⇒ hard 401). Reachability is over the **Agent Engine PSC interface** into **VPC vd-net** and the PSC endpoint at 10.10.0.2 (shown as the grey *PSC reachability* support edge).
5. **5 OBO exchange** (id) — for the Snowflake target, Apigee's `ServiceCallout` performs the Entra `jwt-bearer` / `on_behalf_of` exchange (`assertion=<user token>`, `scope=<snowflake-resource>/session:role-any`), fetching the middle-tier **client secret** from the Apigee KVM / **Secret Manager** (the second blue-dashed edge). `PopulateCache` keys the result by user × resource; `AssignMessage` swaps in the Snowflake-audienced bearer. These four policies are held *inside* the one Apigee box per service-altitude.
6. **6 Snowflake bearer** (req) — Apigee forwards the injected bearer to the private **Cloud Run snowflake** stub, which sets `X-Snowflake-Authorization-Token-Type: OAUTH`. In parallel, the gateway-identity branch — **6a / 6b GoogleIDToken** — mints a Google ID token from the Apigee proxy service account (audience = the Cloud Run URL) for the IAM-gated **SAP** and **orders** stubs (no OBO, business logic only).
7. **7 OAUTH bearer → RLS** (req) — the snowflake stub forwards the OAUTH bearer to **Snowflake**, where External OAuth maps `upn` → user and **Cortex Analyst** answers over the `semantic_view` under per-user **RLS**.

## Provenance
- **OBO policy chain (steps 4–6) and the two egress identities** — `infra/apigee/README.md` (`vd-snowflake-obo`: `EV-ExtractUserToken` → `VerifyJWT-User` → `KVO-GetSecret` → `SC-OBO` → `EV-OBOToken` → `AM-SetBearer`; the gateway proxies `vd-sap-gw` / `vd-orders-gw` with `<GoogleIDToken>`); `docs/decisions.md` D3/D4/D5; `docs/adr/0001-managed-obo-and-central-governance.md`.
- **Identity & OBO numbered exchange + "no bearer ⇒ hard 401"** — `docs/architecture.md` (Identity & OBO; Authorization — delegated to Snowflake RLS).
- **Snowflake / Cortex Analyst / External OAuth / RLS** — `docs/architecture.md` (Data backend); `docs/decisions.md` D2.
- **Cloud Run stubs (private, PSC-only; snowflake forwards OBO bearer with `X-Snowflake-Authorization-Token-Type: OAUTH`; SAP/orders IAM-gated)** — `docs/architecture.md` (Tool backends); `stubs/`.
- **Agent forwards JWT, holds zero token code; egress via `agent_kit`** — `lib/README.md`, `lib/CLAUDE.md`, `agent/src/order_triage/tools.py` (`_apigee` → `kit.call_apigee`; `query_orders` → `/snowflake/ask`).
- **PSC reachability (VPC vd-net, PSC endpoint 10.10.0.2, Agent Engine PSC interface)** — `infra/apigee/README.md` (instance is PSC-only; forwarding rule `vd-apigee-psc` → 10.10.0.2); root memory note on Agent Engine PSC-Interface.
- **Entra client secret in Apigee KVM / Secret Manager (out of TF state)** — `infra/apigee/README.md` (KVM `vd-entra` / `entra_client_secret`); `infra/CLAUDE.md`; `docs/decisions.md` D3.
