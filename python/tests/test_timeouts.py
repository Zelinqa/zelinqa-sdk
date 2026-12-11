"""Timeouts the clients hand to the HTTP transport.

``timeout`` bounds each read, write and pool wait of an attempt, as before.
Opening the connection is bounded by 5 seconds, or by ``timeout`` when it is
shorter, so an unreachable host fails fast instead of holding each attempt for
the whole ``timeout``.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from spec_examples import CONFIGURATION_PUBLIEE, SESSION_NEUVE
from zelinqa import (
    AsyncZelinqaClient,
    AsyncZelinqaConfigurationClient,
    ZelinqaClient,
    ZelinqaConfigurationClient,
)

API_KEY = "nbq_live_test"
BASE_URL = "https://api.example.test"

#: ``(timeout argument, expected timeouts)``; ``None`` keeps the default.
CASES = [
    (None, {"connect": 5.0, "read": 30.0, "write": 30.0, "pool": 30.0}),
    (60.0, {"connect": 5.0, "read": 60.0, "write": 60.0, "pool": 60.0}),
    (2.0, {"connect": 2.0, "read": 2.0, "write": 2.0, "pool": 2.0}),
]


class TimeoutRecorder:
    """Answers ``payload`` and keeps the timeouts each request carried."""

    def __init__(self, payload: dict[str, Any] = SESSION_NEUVE) -> None:
        self.payload = payload
        self.timeouts: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.timeouts.append(dict(request.extensions["timeout"]))
        return httpx.Response(200, json=self.payload)


def _kwargs(timeout: float | None) -> dict[str, Any]:
    return {} if timeout is None else {"timeout": timeout}


@pytest.mark.parametrize(("timeout", "expected"), CASES)
def test_sync_client_bounds_the_connection_separately(
    timeout: float | None, expected: dict[str, float]
) -> None:
    recorder = TimeoutRecorder()
    transport = httpx.MockTransport(recorder)
    with ZelinqaClient(API_KEY, base_url=BASE_URL, transport=transport, **_kwargs(timeout)) as c:
        c.get_session("ses_01J8Z")
    assert recorder.timeouts == [expected]


@pytest.mark.parametrize(("timeout", "expected"), CASES)
async def test_async_client_bounds_the_connection_separately(
    timeout: float | None, expected: dict[str, float]
) -> None:
    recorder = TimeoutRecorder()
    transport = httpx.MockTransport(recorder)
    async with AsyncZelinqaClient(
        API_KEY, base_url=BASE_URL, transport=transport, **_kwargs(timeout)
    ) as client:
        await client.get_session("ses_01J8Z")
    assert recorder.timeouts == [expected]


@pytest.mark.parametrize(("timeout", "expected"), CASES)
async def test_configuration_clients_bound_the_connection_separately(
    timeout: float | None, expected: dict[str, float]
) -> None:
    recorder = TimeoutRecorder(CONFIGURATION_PUBLIEE)
    transport = httpx.MockTransport(recorder)
    with ZelinqaConfigurationClient(
        API_KEY, base_url=BASE_URL, transport=transport, **_kwargs(timeout)
    ) as sync:
        sync.get_configuration()
    async with AsyncZelinqaConfigurationClient(
        API_KEY, base_url=BASE_URL, transport=transport, **_kwargs(timeout)
    ) as asynchronous:
        await asynchronous.get_configuration()
    assert recorder.timeouts == [expected, expected]
