"""
NovelaViva Studio - Scraper Extraction Strategies
=================================================
Modular Strategy Pattern for extracting chapters from various web novel websites,
featuring heuristic fallback parsing and automatic next-chapter link discovery.
"""

from abc import ABC, abstractmethod
import re
from typing import List, Optional
from urllib.parse import urljoin
from bs4 import BeautifulSoup, Tag

from scripts.scraping.cleaner import ContentCleaner
from scripts.scraping.models import ExtractionError, ScrapedChapter
from scripts.scraping.url_guard import validar_enlace_navegacion


class BaseScraperStrategy(ABC):
    """Abstract base class for site-specific novel chapter extraction strategies."""

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        """Determines whether this strategy can handle the given URL."""
        pass

    @abstractmethod
    def extract(self, soup: BeautifulSoup, url: str, custom_selector: Optional[str] = None) -> ScrapedChapter:
        """Extracts title, content, chapter number, and navigation URLs from the parsed DOM."""
        pass

    def _parse_chapter_number(self, title: str, url: str) -> Optional[int]:
        """Infers the integer chapter number from title text or URL slug."""
        match = re.search(r"\b(?:chapter|cap[ií]tulo|ch)[-_.:\s]*(\d+)\b", title, re.IGNORECASE)
        if match:
            return int(match.group(1))

        match_url = re.search(r"[-_/](?:chapter|cap[ií]tulo|ch)?[-_]?(\d+)(?:/|\.html)?$", url, re.IGNORECASE)
        if match_url:
            return int(match_url.group(1))

        return None

    def _find_link(self, soup: BeautifulSoup, base_url: str, selectors: List[str], text_patterns: List[str]) -> Optional[str]:
        """Discovers navigation hyperlinks matching CSS selectors or anchor text patterns."""
        for sel in selectors:
            for a in soup.select(sel):
                href = a.get("href")
                if href and isinstance(href, str):
                    validada = validar_enlace_navegacion(base_url, href)
                    if validada:
                        return validada

        for a in soup.find_all("a", href=True):
            text = a.get_text().strip().lower()
            if any(p in text for p in text_patterns):
                href = a["href"]
                if isinstance(href, str):
                    validada = validar_enlace_navegacion(base_url, href)
                    if validada:
                        return validada

        return None


class NovelFullStrategy(BaseScraperStrategy):
    """Extraction strategy for NovelFull, AllNovel, BoxNovel, and ReadNovelFull families."""

    DOMAINS = ["novelfull.", "allnovel.", "boxnovel.", "readnovelfull."]

    def can_handle(self, url: str) -> bool:
        return any(d in url.lower() for d in self.DOMAINS)

    def extract(self, soup: BeautifulSoup, url: str, custom_selector: Optional[str] = None) -> ScrapedChapter:
        selector = custom_selector or "#chr-content, .chr-c, .chapter-text, #chapter-content"
        container = soup.select_one(selector)
        if not container:
            raise ExtractionError(url, f"Could not find chapter container matching '{selector}'")

        title_el = soup.select_one("h2 .chr-title, h1.chr-title, h2, h1")
        title = title_el.get_text().strip() if title_el else ""

        next_url = self._find_link(soup, url, ["a#next_chap", "a.next_chap"], ["next chapter", "next", "siguiente"])
        prev_url = self._find_link(soup, url, ["a#prev_chap", "a.prev_chap"], ["prev chapter", "previous", "anterior"])
        content = ContentCleaner.clean_element(container)
        chap_num = self._parse_chapter_number(title, url)

        return ScrapedChapter(title=title, content=content, chapter_number=chap_num, next_url=next_url, prev_url=prev_url, source_url=url)


class RoyalRoadStrategy(BaseScraperStrategy):
    """Extraction strategy for RoyalRoad chapters."""

    def can_handle(self, url: str) -> bool:
        return "royalroad.com" in url.lower()

    def extract(self, soup: BeautifulSoup, url: str, custom_selector: Optional[str] = None) -> ScrapedChapter:
        selector = custom_selector or ".chapter-inner.chapter-content, .user-content"
        container = soup.select_one(selector)
        if not container:
            raise ExtractionError(url, f"Could not find RoyalRoad chapter container matching '{selector}'")

        title_el = soup.select_one("h1.font-white, h1")
        title = title_el.get_text().strip() if title_el else ""

        next_url = self._find_link(soup, url, ["a[href*='/chapter/']:-soup-contains('Next')"], ["next"])
        prev_url = self._find_link(soup, url, ["a[href*='/chapter/']:-soup-contains('Previous')"], ["previous"])
        content = ContentCleaner.clean_element(container)
        chap_num = self._parse_chapter_number(title, url)

        return ScrapedChapter(title=title, content=content, chapter_number=chap_num, next_url=next_url, prev_url=prev_url, source_url=url)


class GenericStrategy(BaseScraperStrategy):
    """Universal heuristic strategy for arbitrary web novel platforms."""

    CANDIDATE_SELECTORS = [
        "article",
        "div[itemprop='articleBody']",
        "#chapter-content",
        ".chapter-content",
        "#chr-content",
        ".chr-c",
        ".cha-content",
        ".entry-content",
        ".reading-content",
        ".chapter-inner",
        ".user-content",
        "#content",
        ".content",
        ".post-content"
    ]

    def can_handle(self, url: str) -> bool:
        return True  # Fallback for any URL

    def extract(self, soup: BeautifulSoup, url: str, custom_selector: Optional[str] = None) -> ScrapedChapter:
        container: Optional[Tag] = None

        if custom_selector:
            container = soup.select_one(custom_selector)
        else:
            for sel in self.CANDIDATE_SELECTORS:
                cand = soup.select_one(sel)
                if cand and len(cand.get_text().strip()) >= 20:
                    container = cand
                    break

        if not container:
            # Fallback: find container with longest text content
            best_len = 0
            for tag in soup.find_all(["div", "section", "article"]):
                text_len = len(tag.get_text().strip())
                if text_len > best_len:
                    best_len = text_len
                    container = tag

        if not container or len(container.get_text().strip()) < 10:
            raise ExtractionError(url, "No suitable text container found with substantial narrative content")

        title_el = soup.select_one("h1.chapter-title, h1.entry-title, h1, h2.chapter-title, h2, title")
        title = title_el.get_text().strip() if title_el else ""

        next_url = self._find_link(
            soup,
            url,
            ["a[rel='next']", "a#next_chap", "a.next_chap", "a.next-chapter", "a.next-page"],
            ["next chapter", "next", "siguiente", "next »", "»", ">|"]
        )
        prev_url = self._find_link(
            soup,
            url,
            ["a[rel='prev']", "a#prev_chap", "a.prev_chap", "a.prev-chapter", "a.prev-page"],
            ["previous chapter", "previous", "prev", "anterior", "«", "|<"]
        )
        content = ContentCleaner.clean_element(container)
        chap_num = self._parse_chapter_number(title, url)

        return ScrapedChapter(title=title, content=content, chapter_number=chap_num, next_url=next_url, prev_url=prev_url, source_url=url)


class StrategyRegistry:
    """Registry managing available scraper strategies and selecting the best match."""

    def __init__(self) -> None:
        self.strategies: List[BaseScraperStrategy] = [
            NovelFullStrategy(),
            RoyalRoadStrategy(),
            GenericStrategy()  # Must always remain last as fallback
        ]

    def register(self, strategy: BaseScraperStrategy, priority: bool = True) -> None:
        """Registers a new strategy at high priority or right before GenericStrategy."""
        if priority:
            self.strategies.insert(0, strategy)
        else:
            idx_gen = next(
                (i for i, s in enumerate(self.strategies) if isinstance(s, GenericStrategy)),
                len(self.strategies),
            )
            self.strategies.insert(idx_gen, strategy)

    def get_strategy(self, url: str) -> BaseScraperStrategy:
        """Returns the first strategy capable of handling the URL."""
        for strat in self.strategies:
            if strat.can_handle(url):
                return strat
        return self.strategies[-1]
