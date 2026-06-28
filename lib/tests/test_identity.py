"""Hermetic tests for the per-request user-identity read."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_kit.infra.identity import user_jwt


def test_returns_jwt_from_session_state():
    ctx = SimpleNamespace(state={"user_jwt": "tok-123"})
    assert user_jwt(ctx) == "tok-123"


def test_missing_token_fails_closed():
    with pytest.raises(PermissionError):
        user_jwt(SimpleNamespace(state={}))


def test_no_state_fails_closed():
    with pytest.raises(PermissionError):
        user_jwt(SimpleNamespace(state=None))


def test_no_context_fails_closed():
    with pytest.raises(PermissionError):
        user_jwt(None)
