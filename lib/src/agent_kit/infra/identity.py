"""Per-request user identity — the inbound on-behalf-of (OBO) bearer.

The signed-in user's JWT is seeded into the ADK session state by the caller (the app, via
`create_session(state={"user_jwt": ...})`). A tool reads it from its `ToolContext` and
forwards it to the gateway as the bearer; the agent mints nothing and makes no authorization
decision itself. Authorization stays with the gateway (coarse `VerifyJWT`) and the target
system (Snowflake RLS).

The JWT is read from session state, never from the model, so the model can neither see nor
influence the bearer.
"""

from __future__ import annotations


def user_jwt(tool_context) -> str:
    """The signed-in user's JWT from ADK session state.

    Raises `PermissionError` when no token is present — the caller must forward the user token,
    and a missing bearer must fail closed (RLS is meaningless without a real principal).
    """
    state = getattr(tool_context, "state", None) if tool_context else None
    jwt = (state or {}).get("user_jwt")
    if not jwt:
        raise PermissionError(
            "no user_jwt in session state — the caller must forward the user token"
        )
    return jwt
