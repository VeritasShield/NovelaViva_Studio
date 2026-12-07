"""
NovelaViva Studio - Scraper Domain Models & Exceptions
======================================================
Defines immutable data structures and custom error classes for web scraping.
"""

from dataclasses import dataclass
from typing import Optional


class ScraperError(Exception):
    """Base exception for all scraper-related failures."""
    pass


class ScraperHttpError(ScraperError):
    """Raised when an HTTP error status code is returned (4xx, 5xx)."""
    def __init__(self, status_code: int, url: str, message: str = "") -> None:
        self.status_code = status_code
        self.url = url
        super().__init__(f"HTTP {status_code} requesting {url}: {message}".strip())


class RateLimitError(ScraperHttpError):
    """Raised when the remote server returns HTTP 429 Too Many Requests."""
    def __init__(self, url: str, retry_after: Optional[float] = None) -> None:
        self.retry_after = retry_after
        super().__init__(429, url, f"Rate limited (retry after {retry_after}s)" if retry_after else "Rate limited")


class ExtractionError(ScraperError):
    """Raised when chapter title or narrative content cannot be extracted from HTML."""
    def __init__(self, url: str, reason: str) -> None:
        self.url = url
        self.reason = reason
        super().__init__(f"Failed to extract chapter content from {url}: {reason}")


class NovelDirectoryError(ScraperError):
    """Raised when novel destination directory is invalid or inaccessible."""
    pass


@dataclass(frozen=True)
class ScrapedChapter:
    """Immutable representation of an extracted novel chapter."""
    title: str
    content: str
    chapter_number: Optional[int]
    next_url: Optional[str]
    prev_url: Optional[str]
    source_url: str

