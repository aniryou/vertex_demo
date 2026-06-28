# Evaluation plane — Gen AI Evaluation Service

The quality loop that grades the agent's behavior on two cadences: an **offline CI gate** before
deploy, and a scheduled job that reproduces **"online" evaluation** over sampled live traces. The
**Vertex AI Gen AI Evaluation Service** supplies the judges (correctness / faithfulness /
groundedness + trajectory / tool-selection); since it runs batch/offline, the online behavior is
reproduced as a **scheduled Cloud Run job** rather than an inline interceptor.

![Evaluation plane — Gen AI Evaluation Service](evaluation-architecture.svg)

**Legend** — official Google Cloud icons, left → right. Edges: **solid dark** = data/eval path ·
**blue dashed** = identity/gate decision · **grey** = supporting (findings, re-ingest, judging).
The primary online path is numbered `1…6`; the CI gate is the lower track.

## How to read it — two tracks and a loop

**Online evaluation (scheduled, top).** **Cloud Scheduler** fires the cron trigger (`1`) into a
**Cloud Run eval job**, which pulls **sampled `gen_ai` spans** from **Cloud Trace** (`2`) and the
matching **request-response logs** from **BigQuery** (`3`). It hands each sampled turn to the
**Gen AI Evaluation Service** (`4`), which runs the metric **judges on Gemini** (scoring each turn
for correctness, faithfulness, groundedness, and tool/trajectory quality). The service writes
**scores to BigQuery keyed by `trace_id`** (`5`) — so a score joins back to the exact trace that
produced it — and emits an **SLO metric to Cloud Monitoring** (`6`) for quality alerts. Eval
**findings feed back to the knowledge corpus** (grey): low-groundedness turns point at policy docs
to revise, which re-ingest into the **RAG Engine** corpus from **Cloud Storage**. That return edge
is what makes this a loop, not a DAG.

**CI eval gate (offline, bottom).** A push to the **GitHub mono-repo** — which holds the **golden
eval set** — runs **GitHub Actions** (WIF, path-filtered), which executes the **offline CI eval
gate** against the golden cases. Only a **pass** authorizes the **Agent Engine deploy** (blue
dashed = the gate decision), so a regression in answer quality blocks the release the same way a
failing unit test would.

## Scope

This plane shows the evaluation cadence and the score/loop-back wiring; it defers the live request
flow (how a turn is produced and traced) to the [end-to-end](end-to-end.md) and
[observability](observability-architecture.md) planes, and the corpus authoring it loops back into
to the [knowledge](knowledge-architecture.md) plane.

## Provenance

- **Online eval job + judges** → the scheduled Cloud Run job pattern and the Gen AI Evaluation
  Service judges are described in [`../architecture.md`](../architecture.md) ("Observability + evals"
  → *Online evaluations*) and tracked in [`../build-plan.md`](../build-plan.md) (M6) and
  [`../decisions.md`](../decisions.md) (Known limitations — online-eval is batch/offline).
- **Trace + req-resp sources** → Cloud Trace `gen_ai` spans and Vertex request-response logging to
  BigQuery — see the [observability plane](observability-architecture.md).
- **Scores joined by `trace_id`** → BigQuery + Cloud Monitoring quality SLOs
  ([`../architecture.md`](../architecture.md), Observability).
- **CI eval gate → deploy** → path-filtered GitHub Actions + WIF + the human-gated deploy
  ([`../architecture.md`](../architecture.md), CI/CD; the [devops plane](devops-architecture.md)).
- **Findings → knowledge** → the RAG corpus re-ingest from Cloud Storage
  ([knowledge plane](knowledge-architecture.md); `../../infra/scripts/rag_corpus.py`).

> Generated from [`specs.json`](specs.json) by the `architecture-skill` renderer — edit the spec
> and re-run, never hand-edit the SVG.
