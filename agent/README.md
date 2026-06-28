# agent/

The reasoning loop: a **Google ADK** agent on **Vertex AI Agent Engine**, model
**Gemini 2.5 Flash-Lite**.

> **Status: built.** See [`../docs/build-plan.md`](../docs/build-plan.md) M2.

## Role

Loads memory, retrieves policy from the RAG corpus, reasons over the ontology, calls back-office
tools **through Apigee** (forwarding the user JWT), screens model turns through Model Armor, and
streams a triage result. Knowledge (skills + `ontology.compiled.json`) is **baked in** from
`../knowledge`.

## GCP stack

| Concern | Binding |
|---|---|
| Framework | Google ADK (`LlmAgent` + `FunctionTool` + `OpenAPIToolset` + `Runner`) |
| Runtime | Vertex AI Agent Engine (`adk deploy agent_engine`) |
| Model | Gemini 2.5 Flash-Lite (step up to Flash/Pro for harder reasoning) |
| Memory | Agent Engine Sessions + Memory Bank (`VertexAi*Service`) |
| RAG | `VertexAiRagRetrieval` over the M1 corpus (`RAG_CORPUS`) |
| Guardrail | Model Armor on the model path |
| Tools | ADK in-process `OpenAPIToolset`, base URL = **Apigee** (all tools) |

## Invariants

- **Forwards the inbound Entra user JWT as the bearer; holds NO token code.** OBO happens in Apigee.
- Decodes the JWT for the `sub` **memory key only — never for authorization**.
- Tool names are ADK snake_case `operationId` — keep ontology bindings aligned.

## Layout

```text
agent/
├── src/order_triage/   # agent.py, tools.py (→ Apigee + RAG), config.py
├── scripts/            # run_local.py, deploy_agent_engine.py, test_deployed_apigee.py
├── pyproject.toml
└── (Dockerfile optional — Agent Engine deploys from source)
```

Knowledge (skills + `ontology.compiled.json` + bindings) is baked in from `../knowledge` at build time.
