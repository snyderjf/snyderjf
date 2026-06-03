"""Tests for the monday.com transport layer (error envelope + retries)."""

from __future__ import annotations

import pytest

from monday_crm.client import MondayAPIError, MondayClient
from monday_crm.config import Config


class FakeResponse:
    def __init__(self, status_code=200, body=None, headers=None, text=""):
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.posts = 0

    def post(self, *args, **kwargs):
        self.posts += 1
        return self._responses.pop(0)


def make_client(session, **overrides):
    config = Config(api_token="t", board_id=1)
    return MondayClient(config, session=session, **overrides)


def test_returns_data_on_success():
    session = FakeSession([FakeResponse(body={"data": {"boards": [{"id": "1"}]}})])
    client = make_client(session)
    data = client.execute("query { boards { id } }")
    assert data == {"boards": [{"id": "1"}]}


def test_graphql_errors_raise():
    session = FakeSession([FakeResponse(body={"errors": [{"message": "bad field"}]})])
    client = make_client(session)
    with pytest.raises(MondayAPIError) as exc:
        client.execute("query { nope }")
    assert "bad field" in str(exc.value)


def test_auth_failure_raises_on_403():
    session = FakeSession([FakeResponse(status_code=403)])
    client = make_client(session)
    with pytest.raises(MondayAPIError) as exc:
        client.execute("query { boards { id } }")
    assert "Authentication" in str(exc.value)


def test_retries_on_429_then_succeeds(monkeypatch):
    monkeypatch.setattr("monday_crm.client.time.sleep", lambda _s: None)
    session = FakeSession([
        FakeResponse(status_code=429, headers={"Retry-After": "0"}),
        FakeResponse(body={"data": {"ok": True}}),
    ])
    client = make_client(session, max_retries=2)
    assert client.execute("query { ok }") == {"ok": True}
    assert session.posts == 2


def test_retries_on_complexity_error_in_200_body(monkeypatch):
    monkeypatch.setattr("monday_crm.client.time.sleep", lambda _s: None)
    session = FakeSession([
        FakeResponse(body={
            "errors": [{"extensions": {"code": "ComplexityException"}}],
            "retry_in_seconds": 0,
        }),
        FakeResponse(body={"data": {"ok": True}}),
    ])
    client = make_client(session, max_retries=2)
    assert client.execute("query { ok }") == {"ok": True}
    assert session.posts == 2


def test_missing_data_key_raises():
    session = FakeSession([FakeResponse(body={"account_id": 1})])
    client = make_client(session)
    with pytest.raises(MondayAPIError):
        client.execute("query { x }")
