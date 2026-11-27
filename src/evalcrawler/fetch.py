from __future__ import annotations

import logging
from typing import Any

import httpx
from tenacity import (
    Retrying,
    before_sleep_log,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

log = logging.getLogger(__name__)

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


class Fetcher:
    """Shared httpx client with tenacity retries for flaky cross-border links."""

    def __init__(
        self,
        proxy: str | None,
        timeout: float,
        retries: int,
        transport: httpx.BaseTransport | None = None,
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
            wait=wait_exponential_jitter(multiplier=2, max=30),
            retry=retry_if_exception_type((httpx.TransportError, RetryableStatus)),
            before_sleep=before_sleep_log(log, logging.WARNING),
            reraise=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def get(self, url: str) -> bytes:
        return self._retry(self._get_once, url)

    def get_text(self, url: str) -> str:
        return self.get(url).decode("utf-8", errors="replace")

    def get_optional(self, url: str) -> bytes | None:
        """GET a URL, returning None for a 404 (used for month/release probing)."""
        try:
            return self.get(url)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise

    def _get_once(self, url: str) -> bytes:
        response = self._client.get(url)
        if response.status_code in RETRY_STATUS:
            raise RetryableStatus(response.status_code, url)
        response.raise_for_status()
        return response.content
