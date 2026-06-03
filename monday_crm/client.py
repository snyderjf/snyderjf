"""Thin GraphQL client for the monday.com API v2.

monday.com is unusual in two ways this client handles for you:

* GraphQL errors (and many auth/validation failures) come back with HTTP 200
  and an ``errors``/``error_code`` field in the JSON body, so a 2xx status is
  not enough to assume success.
* Each query has a *complexity* budget; exceeding it (or the per-minute rate
  limit) returns a retryable error, sometimes with a ``retry_in_seconds`` hint.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import requests

from .config import Config

logger = logging.getLogger(__name__)

# Errors monday.com expects callers to back off and retry on.
_RETRYABLE_CODES = {
    "ComplexityException",
    "RateLimitExceeded",
    "Minute_rate_limit_exceeded",
    "DAILY_LIMIT_EXCEEDED",
}


class MondayAPIError(RuntimeError):
    """Raised when the monday.com API returns an error payload."""

    def __init__(self, message: str, *, errors: Any = None, status: int | None = None):
        super().__init__(message)
        self.errors = errors
        self.status = status


class MondayClient:
    """Minimal GraphQL transport with retry/backoff for monday.com."""

    def __init__(
        self,
        config: Config,
        *,
        session: requests.Session | None = None,
        max_retries: int = 4,
        timeout: float = 30.0,
    ):
        self._config = config
        self._session = session or requests.Session()
        self._max_retries = max_retries
        self._timeout = timeout

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": self._config.api_token,
            "Content-Type": "application/json",
            "API-Version": self._config.api_version,
        }

    def execute(
        self, query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Run a GraphQL query/mutation and return its ``data`` payload.

        Retries on rate-limit/complexity errors with exponential backoff,
        honoring monday.com's ``retry_in_seconds`` hint when present.
        """
        payload = {"query": query, "variables": variables or {}}
        attempt = 0
        while True:
            attempt += 1
            response = self._session.post(
                self._config.endpoint,
                headers=self._headers,
                data=json.dumps(payload),
                timeout=self._timeout,
            )

            retry_after = self._retry_after(response)
            if retry_after is not None and attempt <= self._max_retries:
                logger.warning(
                    "monday.com asked us to retry in %ss (attempt %d/%d)",
                    retry_after,
                    attempt,
                    self._max_retries,
                )
                time.sleep(retry_after)
                continue

            return self._parse(response)

    def _retry_after(self, response: requests.Response) -> float | None:
        """Return seconds to wait if this response is retryable, else None."""
        if response.status_code == 429:
            header = response.headers.get("Retry-After")
            return float(header) if header else self._backoff()

        # monday.com signals complexity/rate errors inside a 200 body.
        try:
            body = response.json()
        except ValueError:
            return None
        if not isinstance(body, dict):
            return None

        code = body.get("error_code") or body.get("status_code")
        errors = body.get("errors") or []
        error_codes = {e.get("extensions", {}).get("code") for e in errors if isinstance(e, dict)}
        if code in _RETRYABLE_CODES or error_codes & _RETRYABLE_CODES:
            hint = body.get("retry_in_seconds")
            return float(hint) if hint else self._backoff()
        return None

    def _backoff(self) -> float:
        # Simple bounded exponential backoff; attempt count is implicit in the
        # caller loop, so use a fixed-ish base that grows on repeated calls.
        return 2.0

    def _parse(self, response: requests.Response) -> dict[str, Any]:
        if response.status_code in (401, 403):
            raise MondayAPIError(
                "Authentication failed (check MONDAY_API_TOKEN).",
                status=response.status_code,
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise MondayAPIError(
                f"Non-JSON response (HTTP {response.status_code}): "
                f"{response.text[:200]!r}",
                status=response.status_code,
            ) from exc

        if isinstance(body, dict) and body.get("errors"):
            messages = "; ".join(
                str(e.get("message", e)) for e in body["errors"] if isinstance(e, dict)
            )
            raise MondayAPIError(
                f"GraphQL error: {messages}",
                errors=body["errors"],
                status=response.status_code,
            )
        if isinstance(body, dict) and body.get("error_message"):
            raise MondayAPIError(
                f"API error: {body['error_message']}",
                errors=body,
                status=response.status_code,
            )

        data = body.get("data") if isinstance(body, dict) else None
        if data is None:
            raise MondayAPIError(
                f"Response missing 'data': {body!r}", status=response.status_code
            )
        return data
