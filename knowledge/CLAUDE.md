# CLAUDE.md — knowledge/

The file-based source of truth (ontology + skills + KB). See [`README.md`](README.md) and the root
[`../CLAUDE.md`](../CLAUDE.md) for cross-folder invariants.

> **Status: built.** See [`../docs/build-plan.md`](../docs/build-plan.md) M1.

## Operating notes

- **Build is pure Python** (`pyyaml` + `jsonschema`) — no cloud calls in the validation gate; keep it
  hermetic so CI is fast and offline.
- **Compiled artifacts are committed** and gated by a git-diff drift check (re-compile must be clean).
- **KB ingestion is a post-apply step**, not Terraform: docs sync to `gs://<bucket>/kb/`, then
  `rag.import_files` ingests into the RAG corpus. `import_files` has **no exclude filter** — use an
  inclusion glob (`gs://bucket/kb/**/*.md`) and omit non-doc files (e.g. `index.yaml`) by layout.
- The agent **bakes knowledge in-tree** (skills + bindings + `ontology.compiled.json` copied into the
  image / source at build time) — a `knowledge/` change therefore rebuilds the agent.
- Prefer built-ins / existing deps over custom code.
