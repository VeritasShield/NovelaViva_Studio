"""
NovelaViva Studio - Scraper HTTP Network Client
===============================================
Resilient HTTP client with browser emulation headers, polite rate-limiting,
exponential backoff retries, and comprehensive error categorization.
"""

import logging
import time
from typing import List, Optional
from urllib.parse import urljoin
import httpx

from scripts.scraping.models import RateLimitError, ScraperHttpError
from scripts.scraping.url_guard import (
    MAX_HTML_RESPONSE_BYTES,
    MAX_REDIRECTS,
    validar_url_externa,
)

logger = logging.getLogger("NovelaViva.ScraperClient")

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


class HttpClient:
    """Synchronous HTTP client configured with retries, politeness delays, and browser emulation."""

    def __init__(
        self,
        timeout: float = 20.0,
        default_delay: float = 1.0,
        max_retries: int = 3,
        user_agent: Optional[str] = None
    ) -> None:
        self.timeout = timeout
        self.default_delay = default_delay
        self.max_retries = max_retries
        self.headers = {
            "User-Agent": user_agent or DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,es;q=0.8",
            "Sec-Ch-Ua": '"Not-A.Brand";v="99", "Chromium";v="124"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Upgrade-Insecure-Requests": "1"
        }
        self._session = httpx.Client(
            headers=self.headers,
            timeout=self.timeout,
            follow_redirects=False
        )
        self._last_request_time: float = 0.0

    def get(self, url: str, delay: Optional[float] = None) -> str:
        """
        Executes an HTTP GET request with SSRF validation, manual redirect verification,
        10 MB response size limit, rate limiting, and exponential backoff.
        """
        curr_url = validar_url_externa(url)
        delay_seconds = delay if delay is not None else self.default_delay
        self._enforce_politeness_delay(delay_seconds)

        retries = 0
        backoff = 1.5

        while True:
            try:
                target_url = curr_url
                for hop in range(MAX_REDIRECTS + 1):
                    logger.debug("Requesting URL: %s (hop %d, attempt %d/%d)", target_url, hop, retries + 1, self.max_retries + 1)
                    with self._session.stream("GET", target_url) as response:
                        self._last_request_time = time.time()

                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("Location")
                            if not location:
                                raise ScraperHttpError(response.status_code, target_url, "Redirección sin cabecera Location.")
                            if hop >= MAX_REDIRECTS:
                                raise ScraperHttpError(response.status_code, target_url, "Se excedió el límite de 5 redirecciones.")
                            target_url = validar_url_externa(urljoin(target_url, location))
                            continue

                        if response.status_code == 429:
                            retry_after_hdr = response.headers.get("Retry-After")
                            retry_sec = float(retry_after_hdr) if retry_after_hdr and retry_after_hdr.isdigit() else None
                            raise RateLimitError(url=target_url, retry_after=retry_sec)

                        partes: List[bytes] = []
                        total_bytes = 0
                        for chunk in response.iter_bytes(65536):
                            total_bytes += len(chunk)
                            if total_bytes > MAX_HTML_RESPONSE_BYTES:
                                raise ScraperHttpError(413, target_url, "La respuesta HTML excede el límite máximo de 10 MB.")
                            partes.append(chunk)

                        encoding = response.encoding or "utf-8"
                        texto_html = b"".join(partes).decode(encoding, errors="replace")

                        if response.status_code >= 400:
                            raise ScraperHttpError(response.status_code, target_url, texto_html[:200])

                        return texto_html

            except RateLimitError:
                raise

            except (httpx.TimeoutException, httpx.NetworkError, ScraperHttpError) as err:
                status_code = getattr(err, "status_code", 0)
                # Transient HTTP server errors (500, 502, 503, 504) or network failures qualify for retry
                is_transient = status_code in {500, 502, 503, 504} or isinstance(err, (httpx.TimeoutException, httpx.NetworkError))

                if is_transient and retries < self.max_retries:
                    retries += 1
                    sleep_time = backoff ** retries
                    logger.warning("Transient error on %s: %s. Retrying in %.1fs...", url, err, sleep_time)
                    time.sleep(sleep_time)
                    continue

                if isinstance(err, ScraperHttpError):
                    raise
                raise ScraperHttpError(status_code=599, url=url, message=str(err)) from err

    def _enforce_politeness_delay(self, delay_seconds: float) -> None:
        """Paces out requests to adhere to server politeness etiquette."""
        if delay_seconds <= 0 or self._last_request_time <= 0:
            return
        elapsed = time.time() - self._last_request_time
        if elapsed < delay_seconds:
            time.sleep(delay_seconds - elapsed)

    def close(self) -> None:
        """Closes the underlying HTTPX connection pool."""
        self._session.close()

    def __enter__(self) -> "HttpClient":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

