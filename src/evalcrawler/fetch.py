from __future__ import annotations

from typing import Any

import httpx
from loguru import logger
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
}
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


class FetchError(RuntimeError):
    pass


class RetryableStatus(RuntimeError):
    def __init__(self, status: int, url: str) -> None:
        super().__init__(f"{url}: HTTP {status}")
        self.status = status
        self.url = url


def _before_sleep(retry_state: RetryCallState, enabled: bool) -> None:
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    message = "retry {}/{} in {:.1f}s: {}"
    args = (
        retry_state.attempt_number,
        retry_state.retry_object.stop.max_attempt_number
        if hasattr(retry_state.retry_object.stop, "max_attempt_number")
        else "?",
        retry_state.next_action.sleep if retry_state.next_action else 0,
        exc,
    )
    if enabled:
        logger.warning(message, *args)
    else:
        logger.debug(message, *args)


class Fetcher:
    """Shared httpx client with tenacity retries for flaky cross-border links."""

    def __init__(
        self,
        proxy: str | None,
        timeout: float,
        retries: int,
        transport: httpx.BaseTransport | None = None,
        log_retries: bool = True,
    ) -> None:
        self._client = httpx.Client(
            proxy=proxy,
            timeout=httpx.Timeout(timeout, connect=min(30.0, timeout)),
            follow_redirects=True,
            headers=HEADERS,
            trust_env=proxy is None,
            transport=transport,
            limits=httpx.Limits(max_connections=max(8, retries + 4)),
        )
        self._retry = Retrying(
            stop=stop_after_attempt(max(1, retries + 1)),
            wait=wait_random_exponential(multiplier=1.5, max=45),
            retry=retry_if_exception_type((httpx.TransportError, RetryableStatus)),
            before_sleep=lambda state: _before_sleep(state, log_retries),
            reraise=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def get(self, url: str, headers: dict[str, str] | None = None) -> bytes:
        return self._retry(self._get_once, url, headers)

    def get_text(self, url: str, headers: dict[str, str] | None = None) -> str:
        return self.get(url, headers).decode("utf-8", errors="replace")

    def get_optional(self, url: str, headers: dict[str, str] | None = None) -> bytes | None:
        """GET a URL, returning None for a 404 (used for optional boards)."""
        try:
            return self.get(url, headers)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise

    def _get_once(self, url: str, headers: dict[str, str] | None = None) -> bytes:
        response = self._client.get(url, headers=headers)
        if response.status_code in RETRY_STATUS:
            retry_after = response.headers.get("retry-after")
            if retry_after and retry_after.isdigit():
                logger.info("{} asked to retry after {}s", url, retry_after)
            raise RetryableStatus(response.status_code, url)
        response.raise_for_status()
        return response.content
