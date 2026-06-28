# knowledge/

The **source of truth**: the ontology (object/link/action types), the skills (markdown
procedures), and the KB policy docs. File-based — git is the audit log. Ported in spirit from
[`../../bedrock-demo/knowledge`](../../bedrock-demo/knowledge).

> **Status: scaffold** — not yet implemented. See [`../docs/build-plan.md`](../docs/build-plan.md) M1.

## Role

- **Authoring + validation gate:** ontology/skills/bindings validated with pure-Python
  `pyyaml` + `jsonschema`; compiled JSON committed; a git-diff drift gate keeps it honest.
- **Two hand-offs:** skills + `ontology.compiled.json` + bindings are **baked into the agent**
  (M2); KB docs are published to **Cloud Storage** and ingested into a **Vertex AI RAG Engine**
  managed corpus (`gemini-embedding-001`).

## GCP stack

| Concern | Binding |
|---|---|
| KB store | Cloud Storage (`gs://<bucket>/kb/`) → Vertex AI RAG Engine managed corpus |
| Embeddings | `gemini-embedding-001` (replaces Titan v2) |
| Ingestion | `rag.import_files` LRO (post-apply `make ingest`) |
| Build | pure-Python `pyyaml` / `jsonschema` (unchanged from AWS) |

## Planned layout

```text
knowledge/
├── ontology/      # object/link/action types (yaml)
├── skills/        # markdown procedures baked into the agent
├── kb/            # policy docs → GCS → RAG corpus
├── schema/        # json-schema for ontology + bindings
└── build/         # compiled artifacts (committed)
```
