"""SAP credit API — a stand-in for an SAP credit service (Cloud Run tool backend).

Called on the **agent/gateway identity** (no per-user RBAC). In the deployed stack the
caller is Apigee, presenting a Google OIDC ID token to Cloud Run IAM; this service holds
no app-layer key and enforces only business logic. In-memory credit data — a separate
system from the orders warehouse.
"""
from __future__ import annotations

from fastapi import FastAPI

_CREDIT = {
    "C-001": {"on_hold": False, "available_credit": 488_000, "balance": 12_000},
    "C-002": {"on_hold": True, "available_credit": 0, "balance": 50_000},
    "C-003": {"on_hold": False, "available_credit": -15_000, "balance": 45_000},
    "C-004": {"on_hold": False, "available_credit": 745_000, "balance": 5_000},
    "C-005": {"on_hold": False, "available_credit": 120_000, "balance": 30_000},
    "C-006": {"on_hold": True, "available_credit": -2_000, "balance": 22_000},
}

app = FastAPI(title="SAP Credit API", version="1.0.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/credit-status/{customer_id}")
def credit_status(customer_id: str) -> dict:
    """Return the SAP credit status for a customer."""
    record = _CREDIT.get(customer_id)
    if record is None:
        return {"customer_id": customer_id, "known": False, "on_hold": False, "available_credit": 0, "currency": "USD"}
    return {"customer_id": customer_id, "known": True, "currency": "USD", **record}
