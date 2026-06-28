"""Vertex AI RAG Engine retrieval — the knowledge-base tool transport.

`rag_retrieve` queries a Vertex AI RAG Engine corpus and flattens the hits into
`{"passages": [{"source", "text"}]}`. The corpus id, project, and location are explicit
arguments (no global config) so any agent can reuse it; the consuming agent wraps this in its
own named function tool, because ADK derives the tool's name, description, and argument schema
from that wrapper's signature and docstring.

`vertexai` is imported lazily inside the helpers, so `import agent_kit` needs no GCP SDK and the
hermetic tests stay offline. RAG is a direct Vertex call — it is not a governed backend, so it
does not traverse the Apigee gateway.
"""

from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=4)
def _init_vertex(project: str, location: str) -> bool:
    """Initialize the Vertex SDK once per (project, location). Cached so repeated tool calls
    in one runtime don't re-init."""
    import vertexai

    vertexai.init(project=project, location=location)
    return True


def rag_retrieve(
    query: str,
    *,
    corpus: str,
    project: str,
    location: str,
    top_k: int = 4,
    max_chars: int = 1200,
) -> dict:
    """Retrieve the top-k passages for `query` from a Vertex AI RAG Engine corpus.

    Returns `{"passages": [{"source": <gs:// uri>, "text": <chunk>}]}`; each passage text is
    trimmed to `max_chars` to keep the tool result compact.
    """
    from vertexai import rag

    _init_vertex(project, location)
    res = rag.retrieval_query(
        text=query,
        rag_resources=[rag.RagResource(rag_corpus=corpus)],
        rag_retrieval_config=rag.RagRetrievalConfig(top_k=top_k),
    )
    return {
        "passages": [
            {"source": getattr(c, "source_uri", ""), "text": (c.text or "").strip()[:max_chars]}
            for c in res.contexts.contexts
        ]
    }
