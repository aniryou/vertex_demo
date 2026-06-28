"""Deploy/update the order-triage agent on Vertex AI Agent Engine, WITH a PSC interface.

The PSC interface (a VPC network attachment in vd-net) lets the deployed engine egress to
RFC1918 addresses in that VPC — specifically the PSC-only Apigee eval runtime at 10.10.0.2,
the single governed gateway for all tool calls. Honors decision D1 (engine stays the runtime).

    set -a; . ./.env; set +a   # optional; defaults below target the sandbox
    uv run --with 'google-cloud-aiplatform[agent_engines]' --with google-adk \
      python agent/scripts/deploy_agent_engine.py

Omitting AGENT_ENGINE_ID CREATEs a new engine (this is how the live PSC-I engine was
made — PSC-I must be set at create time, and only
the vertexai `package_spec` path accepts it). NOTE: updating an existing `deployment_source`
engine (e.g. one made by `adk deploy agent_engine`) in place FAILS — the API rejects switching
to `package_spec`, and PSC-I cannot be PATCHed onto a deployed engine. So: create fresh with PSC-I.
"""
import os
import pathlib
import shutil
import sys
import tempfile

import vertexai
from vertexai import agent_engines
from vertexai.preview.reasoning_engines import AdkApp

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
STAGING = os.environ.get("STAGING_BUCKET", "")  # e.g. gs://<project-id>-vertex-demo-artifacts
ENGINE = os.environ.get("AGENT_ENGINE_ID")  # full resource name to update; unset ⇒ create
NETWORK_ATTACHMENT = os.environ.get("AE_NETWORK_ATTACHMENT", "vd-ae-psc-na")

AGENT_SRC = pathlib.Path(__file__).resolve().parents[1] / "src"
LIB_SRC = pathlib.Path(__file__).resolve().parents[2] / "lib" / "src"
# order_triage is a thin consumer of agent_kit (../lib): both must be importable here (to build
# the AdkApp) and shipped to the engine (below).
sys.path[:0] = [str(AGENT_SRC), str(LIB_SRC)]
from order_triage import root_agent  # noqa: E402

REQUIREMENTS = [
    line.strip()
    for line in (AGENT_SRC / "order_triage" / "requirements.txt").read_text().splitlines()
    if line.strip() and not line.startswith("#")
]


def main() -> None:
    vertexai.init(project=PROJECT, location=LOCATION, staging_bucket=STAGING)
    app = AdkApp(agent=root_agent, enable_tracing=True)
    # cloudpickle serializes root_agent by reference (order_triage.* + agent_kit.*), so BOTH
    # packages must be importable by their bare name on the engine. extra_packages preserves
    # paths RELATIVE to CWD, so stage both as flat siblings in a temp dir and chdir there (an
    # absolute path lands wrong → "No module named 'order_triage'").
    build = pathlib.Path(tempfile.mkdtemp(prefix="vd-agent-engine-"))
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(AGENT_SRC / "order_triage", build / "order_triage", ignore=ignore)
    shutil.copytree(LIB_SRC / "agent_kit", build / "agent_kit", ignore=ignore)
    os.chdir(str(build))
    # Pass a dict (not a proto): the SDK builds its own PscInterfaceConfig and rejects a foreign
    # proto class; proto-plus message fields accept a dict.
    kwargs = dict(
        agent_engine=app,
        requirements=REQUIREMENTS,
        extra_packages=["order_triage", "agent_kit"],
        psc_interface_config={"network_attachment": NETWORK_ATTACHMENT},
        display_name="order-triage",
        description="Order-triage agent (ADK+Gemini); tool egress via Apigee over PSC-I; RAG policy grounding.",
    )
    if ENGINE:
        print(f"Updating in place: {ENGINE}  (network_attachment={NETWORK_ATTACHMENT})")
        remote = agent_engines.update(resource_name=ENGINE, **kwargs)
    else:
        print(f"Creating new engine  (network_attachment={NETWORK_ATTACHMENT})")
        remote = agent_engines.create(**kwargs)
    print("RESOURCE:", getattr(remote, "resource_name", remote))


if __name__ == "__main__":
    main()
