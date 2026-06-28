# stubs/

Three back-office tool services — **SAP credit**, **order-actions**, **Snowflake/data** — as
FastAPI apps on **Cloud Run**, **private** and reachable only through Apigee. Ported from
[`../../bedrock-demo/stubs`](../../bedrock-demo/stubs) (Lambda → Cloud Run).

> **Status: scaffold** — not yet implemented. See [`../docs/build-plan.md`](../docs/build-plan.md) M3.

## Role

The agent's tool backends, surfaced as ADK tools via each service's committed `openapi.json` (the
**Apigee proxy contract**). Consumed-not-owned — business logic + the Snowflake OBO data path.

## GCP stack

| Concern | Binding |
|---|---|
| Hosting | Cloud Run (FastAPI under `uvicorn`, no mangum), `linux/amd64`, **internal ingress** |
| Reachability | only via Apigee **PSC** attachment (no public/agent-direct path) |
| Snowflake auth | forward the OBO bearer (`X-Snowflake-Authorization-Token-Type: OAUTH`); **no bearer ⇒ 401** |
| Data | Cortex Analyst (NL→SQL) over the `semantic_view`; per-user RLS at Snowflake |
| SAP / orders | called on the **gateway identity** (Apigee mints the call); business logic only |

## Planned layout

```text
stubs/
├── sap_stub/            # app.py + openapi.json (credit status)
├── order_actions_stub/  # app.py + openapi.json (flag order)
├── snowflake_stub/      # app.py + snowflake_client.py + openapi.json (ask / Cortex Analyst)
└── pyproject.toml
```
