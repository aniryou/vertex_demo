"""agent_kit — composable helpers for Google ADK agents on Vertex AI Agent Engine.

The library is pure helpers with zero control flow and zero configuration decisions: the
consuming agent owns assembly (it constructs its own `LlmAgent` and tool surface) and passes
every value — the Apigee gateway base/host, the RAG corpus, project/location — into these
helpers as arguments. There is no app factory, agent spec, or shared config object here.

`import agent_kit` succeeds with only the standard library installed: `vertexai`
(google-cloud-aiplatform) is lazy-imported inside the RAG helper, so importing the package —
and the hermetic tests — needs no GCP SDK and no network.
"""

from __future__ import annotations

from agent_kit.infra import identity
from agent_kit.infra.gateway import call_apigee
from agent_kit.infra.identity import user_jwt
from agent_kit.knowledge.rag import rag_retrieve

__all__ = [
    "call_apigee",
    "identity",
    "rag_retrieve",
    "user_jwt",
]
