"""Order-actions API — records order flags for human review (Cloud Run tool backend).

Called on the **agent/gateway identity** (no per-user RBAC). Authorization (who may flag)
lives at the gateway; this service enforces only the business rule: **only OPEN orders can
be flagged**. The OPEN-only check uses a small in-memory status map here (a stand-in for the
data-service `GET /orders/{id}` read, which is deferred — as in bedrock-demo).
"""
from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

# Stand-in for the order-status read (real version queries the data service).
_ORDER_STATUS = {"O-1001": "SHIPPED", "O-1002": "CLOSED", "O-1003": "OPEN", "O-1004": "OPEN", "O-1005": "CANCELLED"}

app = FastAPI(title="Order Actions API", version="1.0.0")


class FlagRequest(BaseModel):
    reason: str


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/orders/{order_id}/flag")
def flag_order(order_id: str, body: FlagRequest) -> dict:
    """Flag an OPEN order for review. Refuses non-OPEN / unknown orders."""
    status = _ORDER_STATUS.get(order_id)
    if status is None:
        return {"flagged": False, "order_id": order_id, "message": f"No such order {order_id}."}
    if status != "OPEN":
        return {"flagged": False, "order_id": order_id, "status": status,
                "message": f"Order {order_id} is {status}, not OPEN — refusing to flag."}
    return {"flagged": True, "order_id": order_id, "status": status, "reason": body.reason,
            "message": f"Order {order_id} flagged for review: {body.reason}"}
