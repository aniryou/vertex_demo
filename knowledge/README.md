# knowledge/

The **source of truth**: the ontology (object/link/action types), the skills (markdown
procedures), and the KB policy docs. File-based — git is the audit log.

> **Status: built.** See [`../docs/build-plan.md`](../docs/build-plan.md) M1.

## Role

- **Authoring + validation gate:** ontology/skills/bindings validated with pure-Python
  `pyyaml` + `jsonschema`; compiled JSON committed; a git-diff drift gate keeps it honest.
- **Two hand-offs:** skills + `ontology.compiled.json` + bindings are **baked into the agent**
  (M2); KB docs are published to **Cloud Storage** and ingested into a **Vertex AI RAG Engine**
  managed corpus (`text-embedding-005`).

## GCP stack

| Concern | Binding |
|---|---|
| KB store | Cloud Storage (`gs://<bucket>/kb/`) → Vertex AI RAG Engine managed corpus |
| Embeddings | `text-embedding-005` (768-dim, GA) |
| Ingestion | `rag.import_files` LRO (post-apply ingest step) |
| Build | pure-Python `pyyaml` / `jsonschema` |

## Layout

```text
knowledge/
├── ontology/      # object/link/action types (yaml)
├── skills/        # markdown procedures baked into the agent (+ examples/)
├── kb/            # policy docs → GCS → RAG corpus
├── schema/        # json-schema for ontology + bindings
└── build/         # compiled artifacts (committed)
```
