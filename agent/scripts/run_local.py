"""Run the agent locally against the live Gemini + RAG corpus (no Agent Engine deploy).

Validates the reasoning loop end-to-end: retrieve policy → check facts → flag.
    uv run --with google-adk --with google-cloud-aiplatform python agent/scripts/run_local.py
"""
import asyncio
import os
import pathlib
import sys

os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
# Set GOOGLE_CLOUD_PROJECT in your env (or root .env) before running.
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "us-central1")

# order_triage consumes agent_kit (../../lib); put both src roots on the path.
_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "agent" / "src"), str(_ROOT / "lib" / "src")]

from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.genai import types  # noqa: E402

from order_triage import root_agent  # noqa: E402

APP, USER, SESSION = "order-triage", "analyst", "s1"
PROMPT = "Triage order O-1003 for customer C-001. Should it be flagged?"


async def main() -> None:
    sessions = InMemorySessionService()
    await sessions.create_session(app_name=APP, user_id=USER, session_id=SESSION)
    runner = Runner(app_name=APP, agent=root_agent, session_service=sessions)

    msg = types.Content(role="user", parts=[types.Part(text=PROMPT)])
    print(f"PROMPT: {PROMPT}\n" + "-" * 60)
    async for ev in runner.run_async(user_id=USER, session_id=SESSION, new_message=msg):
        for part in (ev.content.parts if ev.content else []) or []:
            if getattr(part, "function_call", None):
                print(f"  → tool call: {part.function_call.name}({dict(part.function_call.args)})")
            elif getattr(part, "function_response", None):
                resp = part.function_response.response
                print(f"  ← {part.function_response.name}: {resp}")
            elif getattr(part, "text", None):
                print(f"\nAGENT: {part.text.strip()}")


if __name__ == "__main__":
    asyncio.run(main())
