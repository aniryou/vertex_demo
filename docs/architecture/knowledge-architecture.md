
![Knowledge plane — ontology · skills · KB → RAG Engine](knowledge-architecture.svg)

This plane zooms into how `vertex-demo`'s knowledge gets authored, validated, published, and retrieved: the file-based `knowledge/` source of truth (ontology + skills + KB) passes a pure-Python build/drift gate, KB policy docs are published to Cloud Storage and ingested into a Vertex AI RAG Engine corpus, and the agent's `search_policies` tool retrieves grounding passages at runtime. It deliberately omits the live request spine, the Apigee egress gateway, the OBO→Snowflake seam, and the build/observe tributaries — see the end-to-end view for those.

**Legend** (icons L→R): GitHub source files (`knowledge/` ontology, skills, KB docs) · Python (JSON Schema, the build/drift gate, `rag_corpus.py`, the `search_policies` tool) · Cloud Storage (`gs://…/kb/`) · Vertex AI (Agent Engine, RAG Engine corpus, Vector Search). Edge kinds: **request** (thick, dark — data/ingest/retrieval) · **identity/token** (blue dashed — here the schemas the gate enforces) · **supporting** (thin grey — the corpus's internal embed+index).

## How to read it
1. **validate** — the ontology YAMLs (object/action/link types + datasources) and the `*.skill.md` skills are validated by the pure-Python build, with the JSON Schema files (`schemas`, the blue dashed edge) supplying the contracts for ontology + bindings. The gate is hermetic (no cloud calls) and a git-diff drift check keeps the committed compiled artifacts honest. Skills + the compiled ontology bake into the agent at build time (not drawn here).
2. **publish kb/** — the KB policy markdown (credit / dispute / order-review) is published to Cloud Storage under `gs://<bucket>/kb/`.
3. **import_files (LRO)** — `rag_corpus.py` runs post-apply (there is no Terraform resource for the corpus), pinning the RAG Engine to Serverless mode and creating/reusing the corpus with the `text-embedding-005` embedding model, then calling `rag.import_files` (a long-running operation it polls).
4. **ingest** — `import_files` reads the docs from Cloud Storage (an inclusion glob over `kb/**/*.md`, since `import_files` has no exclude filter) and ingests them into the corpus.
   - *embed + index* (supporting) — the managed corpus owns chunking, embedding (768-dim), and indexing, backed by Vector Search.
5. **search_policies** — at runtime the Agent Engine calls the `search_policies` FunctionTool. (RAG is a direct Vertex call, not a governed backend, so it does not traverse Apigee.)
6. **retrieval_query · top_k** — the tool runs `rag.retrieval_query` (top_k) against the corpus; the returned `contexts[].text` + `source_uri` passages ground the agent's policy decision.

## Provenance
- **Ontology YAMLs / Skills / KB policy docs** → `knowledge/ontology/{object-types,action-types,link-types,datasources}.yaml`, `knowledge/skills/*.skill.md`, `knowledge/kb/*.md` (+ `knowledge/kb/index.yaml`); folder brief `knowledge/README.md`, `knowledge/CLAUDE.md`.
- **JSON Schema** → `knowledge/schema/{ontology,bindings}.schema.json`.
- **Build + drift gate** → the pure-Python `pyyaml`/`jsonschema` build + git-diff drift check described in `knowledge/CLAUDE.md` and `docs/build-plan.md` M1 (validator script tracked as a follow-up).
- **Cloud Storage** → `gs://<bucket>/kb/`, per `knowledge/README.md` and `docs/architecture.md` ("Knowledge / RAG").
- **rag_corpus.py / RAG Engine corpus / Vector Search** → `infra/scripts/rag_corpus.py` (Serverless mode via the v1beta1 `ragEngineConfig` PATCH, `text-embedding-005`, `rag.import_files`, `rag.retrieval_query`); `docs/architecture.md` "Knowledge / RAG — Vertex AI RAG Engine"; `docs/build-plan.md` M1.
- **search_policies / Agent Engine** → `agent/src/order_triage/tools.py:search_policies` (wraps `kit.rag_retrieve` → `rag.retrieval_query`, a FunctionTool because native `VertexAiRagRetrieval` returns 400 alongside function tools on Gemini); transport in `lib/agent_kit`; `agent/CLAUDE.md`.
