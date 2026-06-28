"""Hermetic tests for RAG retrieval (no GCP — a fake `vertexai` is injected)."""

from __future__ import annotations

import sys
import types

import pytest

from agent_kit.knowledge import rag as rag_helper
from agent_kit.knowledge.rag import rag_retrieve


@pytest.fixture
def fake_vertexai(monkeypatch):
    """Install a stub `vertexai` (+ `vertexai.rag`) so the lazy imports resolve offline."""
    calls = {"init": [], "query": []}

    fake_rag = types.ModuleType("vertexai.rag")

    def retrieval_query(text, rag_resources, rag_retrieval_config):
        calls["query"].append((text, rag_resources, rag_retrieval_config.top_k))
        ctx = [
            types.SimpleNamespace(source_uri="gs://kb/order-review-policy.md", text="  high-value rule  "),
            types.SimpleNamespace(source_uri="gs://kb/credit-policy.md", text="x" * 5000),
            types.SimpleNamespace(source_uri="gs://kb/empty.md", text=None),
        ]
        return types.SimpleNamespace(contexts=types.SimpleNamespace(contexts=ctx))

    fake_rag.retrieval_query = retrieval_query
    fake_rag.RagResource = lambda rag_corpus: types.SimpleNamespace(rag_corpus=rag_corpus)
    fake_rag.RagRetrievalConfig = lambda top_k: types.SimpleNamespace(top_k=top_k)

    fake_vertexai = types.ModuleType("vertexai")
    fake_vertexai.init = lambda project, location: calls["init"].append((project, location))
    fake_vertexai.rag = fake_rag

    monkeypatch.setitem(sys.modules, "vertexai", fake_vertexai)
    monkeypatch.setitem(sys.modules, "vertexai.rag", fake_rag)
    rag_helper._init_vertex.cache_clear()
    yield calls
    rag_helper._init_vertex.cache_clear()


def test_passages_are_shaped_and_trimmed(fake_vertexai):
    out = rag_retrieve("when is review required?", corpus="c1", project="p", location="us-central1", max_chars=1200)
    passages = out["passages"]
    assert [p["source"] for p in passages] == [
        "gs://kb/order-review-policy.md",
        "gs://kb/credit-policy.md",
        "gs://kb/empty.md",
    ]
    assert passages[0]["text"] == "high-value rule"  # stripped
    assert len(passages[1]["text"]) == 1200  # trimmed to max_chars
    assert passages[2]["text"] == ""  # None text tolerated


def test_init_and_top_k_passed_through(fake_vertexai):
    rag_retrieve("q", corpus="c1", project="proj", location="loc", top_k=7)
    assert fake_vertexai["init"] == [("proj", "loc")]
    assert fake_vertexai["query"][0][2] == 7


def test_init_cached_per_project_location(fake_vertexai):
    rag_retrieve("q1", corpus="c", project="proj", location="loc")
    rag_retrieve("q2", corpus="c", project="proj", location="loc")
    assert fake_vertexai["init"] == [("proj", "loc")]  # init once despite two queries
