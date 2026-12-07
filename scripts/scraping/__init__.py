"""
NovelaViva Studio - Scraping Domain Package
===========================================
Modular tools for downloading and sanitizing raw web novel chapters.
"""

from scripts.scraping.client import HttpClient
from scripts.scraping.cleaner import ContentCleaner
from scripts.scraping.models import (
    ExtractionError,
    NovelDirectoryError,
    RateLimitError,
    ScrapedChapter,
    ScraperError,
    ScraperHttpError,
)
from scripts.scraping.strategies import BaseScraperStrategy, GenericStrategy, StrategyRegistry
from scripts.scraping.writer import ChapterWriter

__all__ = [
    "HttpClient",
    "ContentCleaner",
    "ChapterWriter",
    "BaseScraperStrategy",
    "GenericStrategy",
    "StrategyRegistry",
    "ScrapedChapter",
    "ScraperError",
    "ScraperHttpError",
    "RateLimitError",
    "ExtractionError",
    "NovelDirectoryError",
]

