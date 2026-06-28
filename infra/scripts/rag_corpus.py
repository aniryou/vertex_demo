#!/usr/bin/env python3
"""Create (idempotently) the vertex-demo RAG corpus and ingest the KB docs.

Vertex AI RAG Engine has no Terraform resource, so corpus provisioning + ingestion
is this post-apply step (the GCP analog of bedrock-demo's `make ingest`). Uses ADC.

Pins the **Basic** RagManagedDb tier (cost-effective, no idle provisioning — the
default; the Spanner-backed `Scaled` tier is the one that bills when idle).

Run with: uv run --with google-cloud-aiplatform python infra/scripts/rag_corpus.py [--ingest GCS_URI] [--query TEXT]
"""
import argparse
import json
import os
import urllib.request

import google.auth
import google.auth.transport.requests
import vertexai
from vertexai import rag

PROJECT = os.environ.get("GCP_PROJECT_ID", os.environ.get("GOOGLE_CLOUD_PROJECT", ""))
LOCATION = os.environ.get("GCP_REGION", "us-central1")
DISPLAY_NAME = "vertex-demo-policies"
# NOTE: gemini-embedding-001 is "not allowed for use in Vertex RAG yet" (serverless mode,
# 2026-06). Using the RAG-supported text-embedding-005 (768-dim, GA) until it's allowed.
EMBEDDING = "publishers/google/models/text-embedding-005"


def ensure_serverless_mode() -> None:
    """Pin RAG Engine to Serverless mode (no provisioning, pay-per-use, no idle cost).

    The SDK's RagManagedDbConfig(tier=Basic/Scaled) selects *Spanner* mode, which new
    projects can't use in us-central1 without allowlisting. Serverless mode is only
    settable via the v1beta1 ragEngineConfig PATCH, so we call it directly.
    """
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    url = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1beta1/"
        f"projects/{PROJECT}/locations/{LOCATION}/ragEngineConfig"
    )
    req = urllib.request.Request(
        url,
        data=json.dumps({"ragManagedDbConfig": {"serverless": {}}}).encode(),
        method="PATCH",
        headers={"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            done = json.load(r).get("done")
        print(f"RagEngineConfig -> Serverless mode (done={done})")
    except Exception as e:  # pragma: no cover - informational
        print(f"(set serverless mode: {type(e).__name__}: {e})")


def find_or_create():
    for c in rag.list_corpora():
        if c.display_name == DISPLAY_NAME:
            print(f"reusing corpus: {c.name}")
            return c
    # RagManagedDb (Basic tier) is the default backend — passing it explicitly trips an
    # SDK CopyFrom bug, so omit vector_db and only set the embedding model.
    backend = rag.RagVectorDbConfig(
        rag_embedding_model_config=rag.RagEmbeddingModelConfig(
            vertex_prediction_endpoint=rag.VertexPredictionEndpoint(publisher_model=EMBEDDING),
        ),
    )
    c = rag.create_corpus(
        display_name=DISPLAY_NAME,
        description="vertex-demo policy KB (credit / dispute / order-review)",
        backend_config=backend,
    )
    print(f"created corpus: {c.name}")
    return c


def ingest(corpus_name: str, gcs_uri: str) -> None:
    resp = rag.import_files(
        corpus_name=corpus_name,
        paths=[gcs_uri],
        transformation_config=rag.TransformationConfig(
            chunking_config=rag.ChunkingConfig(chunk_size=512, chunk_overlap=100),
        ),
    )
    print(f"ingest from {gcs_uri}: imported={resp.imported_rag_files_count} skipped={resp.skipped_rag_files_count}")


def query(corpus_name: str, text: str) -> None:
    res = rag.retrieval_query(
        text=text,
        rag_resources=[rag.RagResource(rag_corpus=corpus_name)],
        rag_retrieval_config=rag.RagRetrievalConfig(top_k=3),
    )
    print(f"\nquery: {text!r}")
    for ctx in res.contexts.contexts:
        uri = getattr(ctx, "source_uri", "") or getattr(ctx, "source_display_name", "")
        print(f"  [{getattr(ctx, 'score', None)}] {uri}")
        print("    " + (ctx.text or "").strip().replace("\n", " ")[:160])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ingest", metavar="GCS_URI", help="ingest all files under this gs:// prefix")
    ap.add_argument("--query", metavar="TEXT", help="run a retrieval smoke test")
    args = ap.parse_args()

    vertexai.init(project=PROJECT, location=LOCATION)
    ensure_serverless_mode()
    corpus = find_or_create()
    print(f"\nCORPUS_NAME={corpus.name}")
    if args.ingest:
        ingest(corpus.name, args.ingest)
    if args.query:
        query(corpus.name, args.query)


if __name__ == "__main__":
    main()
