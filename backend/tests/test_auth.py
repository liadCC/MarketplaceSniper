"""Auth endpoint integration tests (real DB via the client fixture)."""
from __future__ import annotations

import pytest

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"


async def _register(client, email="a@example.com", username="alice", password="secretpw123"):
    return await client.post(
        REGISTER, json={"email": email, "username": username, "password": password}
    )


async def test_register_returns_tokens(client):
    resp = await _register(client)
    assert resp.status_code == 201
    body = resp.json()
    assert body["accessToken"] and body["refreshToken"]
    assert body["tokenType"] == "bearer"


async def test_register_duplicate_email_conflicts(client):
    await _register(client)
    resp = await _register(client, username="alice2")
    assert resp.status_code == 409


async def test_login_success_and_failure(client):
    await _register(client)
    ok = await client.post(LOGIN, json={"email": "a@example.com", "password": "secretpw123"})
    assert ok.status_code == 200
    bad = await client.post(LOGIN, json={"email": "a@example.com", "password": "wrong"})
    assert bad.status_code == 401


async def test_me_requires_and_accepts_token(client):
    tokens = (await _register(client)).json()
    unauth = await client.get("/api/v1/auth/me")
    assert unauth.status_code in (401, 403)
    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['accessToken']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "a@example.com"


async def test_refresh_issues_new_tokens(client):
    tokens = (await _register(client)).json()
    resp = await client.post(
        "/api/v1/auth/refresh", json={"refreshToken": tokens["refreshToken"]}
    )
    assert resp.status_code == 200
    assert resp.json()["accessToken"]


async def test_password_min_length_validation(client):
    resp = await _register(client, password="short")
    assert resp.status_code == 422
