"""End-to-end test: the DEPLOYED order-triage agent driving Apigee → real backends.

Mints an Entra USER JWT, opens a session on the deployed Agent Engine with the JWT seeded
into session state, and streams a triage query. Confirms the agent's tools reached the real
backends THROUGH Apigee over the engine's PSC interface (Snowflake OBO row data, SAP credit,
order-actions flag) instead of echo stubs.

    set -a; . ./.env; set +a
    uv run --with 'google-cloud-aiplatform[agent_engines]' python agent/scripts/test_deployed_apigee.py

Prints results only, never tokens.
"""
import os
import urllib.parse
import urllib.request
import json

import vertexai
from vertexai import agent_engines

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
# The PSC-I-enabled engine (reaches Apigee at 10.10.0.2). Set via AGENT_ENGINE_ID, e.g.
# projects/<project-number>/locations/us-central1/reasoningEngines/<id>.
ENGINE = os.environ.get("AGENT_ENGINE_ID", "")
TOKEN_ENDPOINT = os.environ["ENTRA_TOKEN_ENDPOINT"]
PROMPT = os.environ.get(
    "PROMPT",
    "Triage order O-1003 for customer C-001. Look it up, check the customer's credit, "
    "cite the governing policy, and flag the order for review if warranted.",
)


def entra_user_token() -> str:
    form = {
        "grant_type": "password",
        "client_id": os.environ["ENTRA_AGENT_APP_ID"],
        "client_secret": os.environ["ENTRA_AGENT_CLIENT_SECRET"],
        "scope": os.environ["ENTRA_AGENT_SCOPE"],
        "username": os.environ["ENTRA_TEST_USER"],
        "password": os.environ["ENTRA_TEST_PASSWORD"],
    }
    req = urllib.request.Request(
        TOKEN_ENDPOINT,
        data=urllib.parse.urlencode(form).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req) as r:
        return json.load(r)["access_token"]


def _parts(ev) -> list:
    content = ev.get("content") if isinstance(ev, dict) else getattr(ev, "content", None)
    if not content:
        return []
    return (content.get("parts") if isinstance(content, dict) else getattr(content, "parts", [])) or []


def main() -> None:
    jwt = entra_user_token()
    vertexai.init(project=PROJECT, location=LOCATION)
    app = agent_engines.get(ENGINE)

    session = app.create_session(user_id="analyst", state={"user_jwt": jwt})
    sid = session["id"] if isinstance(session, dict) else session.id
    print(f"session: {sid}\nPROMPT: {PROMPT}\n" + "-" * 70)

    for ev in app.stream_query(message=PROMPT, user_id="analyst", session_id=sid):
        for part in _parts(ev):
            fc = part.get("function_call") if isinstance(part, dict) else getattr(part, "function_call", None)
            fr = part.get("function_response") if isinstance(part, dict) else getattr(part, "function_response", None)
            tx = part.get("text") if isinstance(part, dict) else getattr(part, "text", None)
            if fc:
                name = fc.get("name") if isinstance(fc, dict) else fc.name
                args = fc.get("args") if isinstance(fc, dict) else dict(fc.args)
                print(f"  → tool call: {name}({args})")
            elif fr:
                name = fr.get("name") if isinstance(fr, dict) else fr.name
                resp = fr.get("response") if isinstance(fr, dict) else fr.response
                print(f"  ← {name}: {resp}")
            elif tx and tx.strip():
                print(f"\nAGENT: {tx.strip()}")


if __name__ == "__main__":
    main()
