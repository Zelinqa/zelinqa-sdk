"""Connections the clients keep for the next request.

httpx closes an idle pooled connection after 5 s by default. The clients keep
one for 50 s, so a conversation that calls the API every few seconds reuses its
connection instead of opening a new one, with a new TLS handshake, each time.
The pool sizes stay httpx's defaults.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from zelinqa import (
    AsyncZelinqaClient,
    AsyncZelinqaConfigurationClient,
    ZelinqaClient,
    ZelinqaConfigurationClient,
)
from zelinqa import _http as http_module

API_KEY = "test_api_key"
BASE_URL = "https://api.example.test"


def _spy(monkeypatch: pytest.MonkeyPatch, name: str) -> list[dict[str, Any]]:
    """Record the keyword arguments each ``httpx`` client is built with."""

    real: Callable[..., Any] = getattr(httpx, name)
    calls: list[dict[str, Any]] = []

    def build(*args: Any, **kwargs: Any) -> Any:
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(http_module.httpx, name, build)
    return calls


def _assert_pool(limits: httpx.Limits) -> None:
    assert limits.keepalive_expiry == 50.0
    assert limits.max_connections == 100
    assert limits.max_keepalive_connections == 20


@pytest.mark.parametrize("client_class", [ZelinqaClient, ZelinqaConfigurationClient])
def test_sync_clients_keep_an_idle_connection_for_fifty_seconds(
    monkeypatch: pytest.MonkeyPatch, client_class: Any
) -> None:
    calls = _spy(monkeypatch, "Client")
    with client_class(API_KEY, base_url=BASE_URL):
        pass
    assert len(calls) == 1
    _assert_pool(calls[0]["limits"])


@pytest.mark.parametrize("client_class", [AsyncZelinqaClient, AsyncZelinqaConfigurationClient])
async def test_async_clients_keep_an_idle_connection_for_fifty_seconds(
    monkeypatch: pytest.MonkeyPatch, client_class: Any
) -> None:
    calls = _spy(monkeypatch, "AsyncClient")
    async with client_class(API_KEY, base_url=BASE_URL):
        pass
    assert len(calls) == 1
    _assert_pool(calls[0]["limits"])
