"""Runtime configuration, resolved from env (with sandbox defaults)."""
import os

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash-lite")

# The live RAG Engine corpus from M1 (knowledge/). Set via RAG_CORPUS, e.g.
# projects/<project-number>/locations/us-central1/ragCorpora/<id>.
RAG_CORPUS = os.environ.get("RAG_CORPUS", "")

# Apigee — the single governed egress gateway. The deployed Agent Engine reaches the PSC-only
# eval runtime over its PSC interface at the private IP, addressed with the envgroup Host header.
# (For a paid/public Apigee, set APIGEE_BASE to the real https hostname and turn TLS verify on.)
APIGEE_BASE = os.environ.get("APIGEE_BASE", "https://10.10.0.2")
APIGEE_HOST = os.environ.get("APIGEE_HOST", "YOUR_GCP_PROJECT_ID.dns-replaceme.example.com")
APIGEE_SKIP_TLS_VERIFY = os.environ.get("APIGEE_SKIP_TLS_VERIFY", "true").lower() == "true"
