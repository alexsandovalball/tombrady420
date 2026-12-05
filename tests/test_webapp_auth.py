import hashlib
import hmac
from urllib.parse import urlencode

import pytest
from starlette.requests import Request

import webhook_server as server
from utils import webapp_security


def signed_data(timestamp):
    fields = {"auth_date": str(timestamp), "user": '{"id":42,"first_name":"Admin"}'}
    key = hmac.digest(b"WebAppData", b"test-token", hashlib.sha256)
    canonical = "\n".join(f"{name}={value}" for name, value in sorted(fields.items()))
    return urlencode({**fields, "hash": hmac.digest(key, canonical.encode(), hashlib.sha256).hex()})


def test_init_data_requires_fresh_unambiguous_signature(monkeypatch):
    monkeypatch.setattr(webapp_security.time, "time", lambda: 10000)
    assert webapp_security.verify_init_data(signed_data(9990), "test-token")
    assert not webapp_security.verify_init_data(signed_data(6300), "test-token")
    assert not webapp_security.verify_init_data(signed_data(10100), "test-token")
    assert not webapp_security.verify_init_data(signed_data(9990) + "&auth_date=9990", "test-token")


@pytest.mark.asyncio
async def test_tracking_rejects_unsigned_request_before_reading_body():
    request = Request({"type": "http", "headers": [], "query_string": b"user_id=42"})
    with pytest.raises(server.HTTPException) as exc:
        await server.track_webapp_user(request)
    assert exc.value.status_code == 401


def test_protected_routes_do_not_accept_url_credentials(monkeypatch):
    monkeypatch.setattr(webapp_security.time, "time", lambda: 10000)
    monkeypatch.setattr(server.Config, "BOT_TOKENS", ["test-token"])
    query = urlencode({"init_data": signed_data(9990)}).encode()
    request = Request({"type": "http", "path": "/", "headers": [], "query_string": query})
    with pytest.raises(server.HTTPException) as exc:
        server._get_authenticated_webapp_user(request)
    assert exc.value.status_code == 401
    assert server._get_validated_init_data(request, allow_preview=True) == ("", -1)


@pytest.mark.asyncio
async def test_webhook_without_secret_refuses_dispatch(monkeypatch):
    async def no_secret(_):
        return None

    monkeypatch.setattr(server, "_get_expected_secret_token_for_registry_bot", no_secret)
    request = Request({"type": "http", "headers": [], "app": server.app})
    response = await server.process_webhook_request(request, "test-registry-id")
    assert response.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize(("body", "expected"), [
    (b"x" * 65537, 413),
    (b'{"logs":[1]}', 400),
    (b'not json', 400),
])
async def test_invalid_telemetry_is_rejected(monkeypatch, body, expected):
    async def receive():
        return {"type": "http.request", "body": body}

    async def check_allowed(*args):
        return None

    monkeypatch.setattr(server, "_check_user_not_blocked", check_allowed)
    request = Request({"type": "http", "headers": []}, receive)
    with pytest.raises(server.HTTPException) as exc:
        await server.webapp_logs(request)
    assert exc.value.status_code == expected
