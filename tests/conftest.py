"""Test fixtures. External HTTP is replaced by httpx.MockTransport - these tests verify our
parsing, error handling, scoping and persistence logic, NOT that providers are reachable.
Live checks are in scripts/check_env.py."""
import json

import httpx
import pytest

from app.config import settings


class Router:
    """Maps (host, path-prefix) to a handler returning httpx.Response."""

    def __init__(self):
        self.routes = []
        self.calls = []

    def add(self, host, prefix, handler):
        self.routes.append((host, prefix, handler))

    def json(self, host, prefix, data, status=200, headers=None):
        self.add(host, prefix, lambda req: httpx.Response(status, json=data, headers=headers or {}))

    def __call__(self, request: httpx.Request):
        self.calls.append(request)
        for host, prefix, handler in self.routes:
            if request.url.host == host and request.url.path.startswith(prefix):
                return handler(request)
        return httpx.Response(404, json={"error": "no mock route"})

    def transport(self):
        return httpx.MockTransport(self)


@pytest.fixture
def router():
    return Router()


@pytest.fixture(autouse=True)
def _no_rate_wait(request, monkeypatch):
    """Rate limiting is tested explicitly in test_rate_limiter; skip the waits elsewhere."""
    if "rate_limiter" not in request.node.name:
        from app.connectors.base import RateLimiter

        async def _nowait(self):
            return None
        monkeypatch.setattr(RateLimiter, "wait", _nowait)


@pytest.fixture(autouse=True)
def _settings(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "hibp_api_key", "test-key")
    monkeypatch.setattr(settings, "brave_api_key", "")
    monkeypatch.setattr(settings, "access_token", "")
    monkeypatch.setattr(settings, "tera_api_key", "k")
    monkeypatch.setattr(settings, "tera_model", "test-model")
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    yield


def dumps(x):
    return json.dumps(x)
