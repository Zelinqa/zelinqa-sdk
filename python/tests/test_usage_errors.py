"""The SDK's own checks raise ``ZelinqaUsageError`` before any request.

It is both a ``ZelinqaError`` and a ``ValueError``: ``except ZelinqaError``
now catches a call the SDK refused, and ``except ValueError`` keeps working.
The messages are unchanged.
"""

from __future__ import annotations

import pickle
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest
import zelinqa
from spec_examples import DECISION_NORMALE, SESSION_NEUVE
from test_answers import pending
from test_configuration_client import async_client as async_configuration_client
from test_configuration_client import sync_client as sync_configuration_client
from test_runtime_client import Recorder, async_client, json_response, sync_client
from zelinqa import (
    ZelinqaClient,
    ZelinqaConfigurationClient,
    ZelinqaError,
    ZelinqaUsageError,
    answer_turn,
)

API_KEY = "test_api_key"
BASE_URL = "https://api.example.test"

OPEN_REQUIRES_TEXT = (
    "An open question requires user_text unless outcome is asked_no_answer or refused"
)
EMPTY_ANSWER = "Empty answer: user_text must contain more than whitespace"


def test_usage_error_is_a_zelinqa_error_and_a_value_error() -> None:
    assert zelinqa.ZelinqaUsageError is zelinqa.errors.ZelinqaUsageError
    assert "ZelinqaUsageError" in zelinqa.__all__
    assert issubclass(ZelinqaUsageError, ZelinqaError)
    assert issubclass(ZelinqaUsageError, ValueError)


def test_usage_error_survives_pickling() -> None:
    restored = pickle.loads(pickle.dumps(ZelinqaUsageError("poll_interval must be positive")))
    assert type(restored) is ZelinqaUsageError
    assert str(restored) == "poll_interval must be positive"


#: ``answer_turn`` checks, with their unchanged messages.
ANSWER_CHECKS: dict[str, tuple[Callable[[], Any], str]] = {
    "no pending question": (
        lambda: answer_turn(None, user_text="Hello"),
        "No pending question. Call next() first.",
    ),
    "unknown rank": (
        lambda: answer_turn(pending(), candidate_rank=2, user_text="Hi"),
        "candidate_rank must identify one pending candidate",
    ),
    "choices on an open question": (
        lambda: answer_turn(pending("open", None), choice_labels=["Email"]),
        "Open questions accept user_text, not choices",
    ),
    "duplicate labels": (
        lambda: answer_turn(pending(), choice_labels=["Email", "Email"]),
        "Duplicate choice labels",
    ),
    "unknown label": (
        lambda: answer_turn(pending(), choice_labels=["Unknown"]),
        "Unknown or ambiguous choice label; use exact displayed labels",
    ),
    "two choices for a single choice": (
        lambda: answer_turn(pending("single_choice", None), choice_labels=["Email", "Téléphone"]),
        "This question accepts only one choice",
    ),
    "free text outside semi-open": (
        lambda: answer_turn(pending("multiple_choice", None), free_text="Other"),
        "Free text is only allowed for semi-open choices",
    ),
    "no choice": (
        lambda: answer_turn(pending(), choice_labels=[]),
        "Select at least one choice; for an unlisted answer, send user_text instead",
    ),
    "open question without text": (lambda: answer_turn(pending("open", None)), OPEN_REQUIRES_TEXT),
    "nothing at all": (
        lambda: answer_turn(pending()),
        "Provide an answer, choices, or an explicit outcome",
    ),
    "blank user_text": (lambda: answer_turn(pending(), user_text="  \t"), EMPTY_ANSWER),
}


@pytest.mark.parametrize(
    ("call", "message"), ANSWER_CHECKS.values(), ids=list(ANSWER_CHECKS.keys())
)
def test_answer_turn_raises_a_usage_error(call: Callable[[], Any], message: str) -> None:
    with pytest.raises(ZelinqaUsageError) as raised:
        call()
    assert str(raised.value) == message


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [({}, OPEN_REQUIRES_TEXT), ({"user_text": "   "}, OPEN_REQUIRES_TEXT)],
    ids=["missing", "blank"],
)
def test_session_answer_raises_a_usage_error_before_sending(
    kwargs: dict[str, Any], message: str
) -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE), json_response(200, DECISION_NORMALE))
    with sync_client(recorder) as client:
        session = client.start_session()
        session.next()
        with pytest.raises(ZelinqaUsageError) as raised:
            session.answer(**kwargs)
    assert str(raised.value) == message
    assert len(recorder.requests) == 2


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [({}, OPEN_REQUIRES_TEXT), ({"user_text": "   "}, OPEN_REQUIRES_TEXT)],
    ids=["missing", "blank"],
)
async def test_async_session_answer_raises_a_usage_error_before_sending(
    kwargs: dict[str, Any], message: str
) -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE), json_response(200, DECISION_NORMALE))
    async with async_client(recorder) as client:
        session = await client.start_session()
        await session.next()
        with pytest.raises(ZelinqaUsageError) as raised:
            await session.answer(**kwargs)
    assert str(raised.value) == message
    assert len(recorder.requests) == 2


def _client(**kwargs: Any) -> ZelinqaClient:
    options: dict[str, Any] = {"base_url": BASE_URL, **kwargs}
    return ZelinqaClient(options.pop("api_key", API_KEY), **options)


#: Constructor and argument checks, with their unchanged messages.
CLIENT_CHECKS: dict[str, tuple[Callable[[], Any], str]] = {
    "blank api_key": (lambda: _client(api_key="  "), "api_key must not be empty"),
    "relative base_url": (
        lambda: _client(base_url="api.example.test"),
        "base_url must be an absolute HTTP(S) URL",
    ),
    "base_url with credentials": (
        lambda: _client(base_url="https://user:secret@api.example.test"),
        "base_url must not contain credentials",
    ),
    "base_url with a query": (
        lambda: _client(base_url="https://api.example.test/?a=1"),
        "base_url must not contain a query string or fragment",
    ),
    "zero timeout": (lambda: _client(timeout=0), "timeout must be greater than zero"),
    "negative max_retries": (
        lambda: _client(max_retries=-1),
        "max_retries must be zero or greater",
    ),
    "blank idempotency_key": (
        lambda: _client().create_session(idempotency_key="  "),
        "idempotency_key must not be empty",
    ),
    "short idempotency_key": (
        lambda: _client().create_session(idempotency_key="short"),
        "idempotency_key must be between 8 and 128 characters",
    ),
    "blank session id": (
        lambda: _client().get_session("  "),
        "path identifiers must not be empty",
    ),
}


@pytest.mark.parametrize(
    ("call", "message"), CLIENT_CHECKS.values(), ids=list(CLIENT_CHECKS.keys())
)
def test_client_checks_raise_a_usage_error(call: Callable[[], Any], message: str) -> None:
    with pytest.raises(ZelinqaUsageError) as raised:
        call()
    assert str(raised.value) == message


def test_a_missing_api_key_raises_a_usage_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ZELINQA_API_KEY", raising=False)
    monkeypatch.delenv("ZELINQA_CONFIGURATION_API_KEY", raising=False)
    with pytest.raises(ZelinqaUsageError) as runtime:
        ZelinqaClient(base_url=BASE_URL)
    with pytest.raises(ZelinqaUsageError) as configuration:
        ZelinqaConfigurationClient(base_url=BASE_URL)
    assert str(runtime.value) == "an API key is required: pass api_key= or set ZELINQA_API_KEY"
    assert str(configuration.value) == (
        "an API key is required: pass api_key= or set "
        "ZELINQA_CONFIGURATION_API_KEY or ZELINQA_API_KEY"
    )


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"poll_interval": 0}, "poll_interval must be greater than zero"),
        ({"poll_interval": float("nan")}, "poll_interval must be greater than zero"),
        ({"timeout": 0}, "timeout must be greater than zero"),
    ],
    ids=["zero-poll-interval", "nan-poll-interval", "zero-timeout"],
)
async def test_wait_for_compilation_raises_a_usage_error_before_sending(
    kwargs: dict[str, float], message: str
) -> None:
    recorder = Recorder(httpx.Response(200, json={}))
    with sync_configuration_client(recorder) as client:
        with pytest.raises(ZelinqaUsageError) as blocking:
            client.wait_for_compilation("cmp_01K2QF", **kwargs)
    async with async_configuration_client(recorder) as asynchronous:
        waiting: Awaitable[Any] = asynchronous.wait_for_compilation("cmp_01K2QF", **kwargs)
        with pytest.raises(ZelinqaUsageError) as non_blocking:
            await waiting
    assert str(blocking.value) == message
    assert str(non_blocking.value) == message
    assert recorder.requests == []
