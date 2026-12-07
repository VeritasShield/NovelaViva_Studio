#!/usr/bin/env python3
"""
NovelaViva Studio - Autonomous Web Novel Scraper CLI
===================================================
Fetches raw novel chapters from web novel websites and saves them as plain text
ready for compilation in `biblioteca_novelas/<slug>/capitulos_crudos/capitulo_{n}.txt`.

Usage:
  # Single chapter:
  python scripts/scraper.py -n mi_novela -u "https://example.com/ch1" -c 1

  # Sequential crawl (following Next links):
  python scripts/scraper.py -n mi_novela -u "https://example.com/ch1" --crawl -m 20

  # URL range pattern:
  python scripts/scraper.py -n mi_novela -u "https://example.com/chapter-{}" -s 1 -e 10
"""

import argparse
import logging
from pathlib import Path
import sys
from typing import List, Optional, Tuple
from bs4 import BeautifulSoup

# Ensure project root is on sys.path for direct script execution
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception as err:
        logging.getLogger("NovelaViva.Scraper").debug(f"No se pudo reconfigurar stdout/stderr UTF-8: {err}")

from scripts.scraping.client import HttpClient
from scripts.scraping.models import ExtractionError, ScrapedChapter, ScraperError
from scripts.scraping.strategies import StrategyRegistry
from scripts.scraping.url_guard import interpolar_url_capitulo
from scripts.scraping.writer import ChapterWriter

logger = logging.getLogger("NovelaViva.Scraper")


class NovelScraper:
    """Orchestrator coordinating HTTP retrieval, strategy selection, cleaning, and persistence."""

    def __init__(
        self,
        timeout: float = 20.0,
        default_delay: float = 1.0,
        biblioteca_dir: Optional[Path] = None
    ) -> None:
        self.client = HttpClient(timeout=timeout, default_delay=default_delay)
        self.registry = StrategyRegistry()
        self.writer = ChapterWriter(biblioteca_dir=biblioteca_dir)

    def scrape_url(
        self,
        url: str,
        novel_slug: str,
        chapter_number: Optional[int] = None,
        custom_selector: Optional[str] = None,
        overwrite: bool = False,
        delay: Optional[float] = None
    ) -> Tuple[Path, ScrapedChapter]:
        """Fetches and extracts a single chapter, saving it as capitulo_{n}.txt."""
        html = self.client.get(url, delay=delay)
        soup = BeautifulSoup(html, "html.parser")
        strategy = self.registry.get_strategy(url)
        chapter = strategy.extract(soup, url, custom_selector=custom_selector)
        path = self.writer.save_chapter(novel_slug, chapter, chapter_number=chapter_number, overwrite=overwrite)
        return path, chapter

    def scrape_range(
        self,
        url_pattern: str,
        novel_slug: str,
        start: int,
        end: int,
        custom_selector: Optional[str] = None,
        delay: float = 1.0,
        overwrite: bool = False
    ) -> List[Path]:
        """Downloads a parameterized range of chapters (e.g. 'https://site.com/ch-{}')."""
        saved: List[Path] = []
        for n in range(start, end + 1):
            url = interpolar_url_capitulo(url_pattern, n, resolver_dns=False)
            print(f"[{n}/{end}] Downloading: {url}...")
            try:
                path, _ = self.scrape_url(
                    url, novel_slug, chapter_number=n, custom_selector=custom_selector, overwrite=overwrite, delay=delay
                )
                saved.append(path)
                print(f"  [OK] Saved to {path.name}")
            except Exception as err:
                logger.error("Failed to download chapter %d from %s: %s", n, url, err, exc_info=True)
                print(f"  [ERROR] Failed: {err}")
        return saved

    def scrape_crawl(
        self,
        start_url: str,
        novel_slug: str,
        max_chapters: int = 10,
        start_chapter: Optional[int] = None,
        custom_selector: Optional[str] = None,
        delay: float = 1.0,
        overwrite: bool = False
    ) -> List[Path]:
        """Sequentially downloads chapters following discovered 'Next' hyperlinks."""
        saved: List[Path] = []
        current_url: Optional[str] = start_url
        current_num = start_chapter

        for i in range(1, max_chapters + 1):
            if not current_url:
                print("No further next-chapter link found. Crawl completed.")
                break

            print(f"[{i}/{max_chapters}] Scraping: {current_url}...")
            try:
                path, chapter = self.scrape_url(
                    current_url,
                    novel_slug,
                    chapter_number=current_num,
                    custom_selector=custom_selector,
                    overwrite=overwrite,
                    delay=delay
                )
                saved.append(path)
                print(f"  [OK] Saved: {path.name} | Title: {chapter.title[:45]}")
                current_url = chapter.next_url
                if current_num is not None:
                    current_num += 1
            except Exception as err:
                logger.error("Crawl error at %s: %s", current_url, err, exc_info=True)
                print(f"  [ERROR] Error: {err}")
                break

        return saved

    def close(self) -> None:
        """Closes the underlying HTTP client."""
        self.client.close()


def main() -> None:
    """CLI entry point for NovelaViva Studio novel scraper."""
    parser = argparse.ArgumentParser(
        description="Autonomous Novel Scraper for NovelaViva Studio",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("-n", "--novel", required=True, help="Target novel slug (e.g. mi_novela_fantasia)")
    parser.add_argument("-u", "--url", required=True, help="Source URL or URL pattern containing '{}'")
    parser.add_argument("-c", "--chapter", type=int, help="Explicit chapter number (for single URL)")
    parser.add_argument("--crawl", action="store_true", help="Crawl sequentially by following 'Next Chapter' links")
    parser.add_argument("-m", "--max-chapters", type=int, default=10, help="Maximum chapters to crawl")
    parser.add_argument("-s", "--start", type=int, help="Start chapter index for URL range")
    parser.add_argument("-e", "--end", type=int, help="End chapter index for URL range")
    parser.add_argument("-d", "--delay", type=float, default=1.0, help="Polite delay between requests (seconds)")
    parser.add_argument("-t", "--timeout", type=float, default=20.0, help="HTTP request timeout (seconds)")
    parser.add_argument("-f", "--overwrite", action="store_true", help="Overwrite existing chapter text files")
    parser.add_argument("--selector", help="Custom CSS selector override for chapter text container")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose debug logging")

    args = parser.parse_args()

    from core.logger_config import setup_logging
    setup_logging(log_level=logging.DEBUG if args.verbose else logging.INFO)

    scraper = NovelScraper(timeout=args.timeout, default_delay=args.delay)

    try:
        if args.start is not None and args.end is not None:
            # Range mode
            results = scraper.scrape_range(
                url_pattern=args.url,
                novel_slug=args.novel,
                start=args.start,
                end=args.end,
                custom_selector=args.selector,
                delay=args.delay,
                overwrite=args.overwrite
            )
            print(f"\n🎉 Successfully downloaded {len(results)} chapters in range {args.start}-{args.end}.")

        elif args.crawl:
            # Crawl mode
            results = scraper.scrape_crawl(
                start_url=args.url,
                novel_slug=args.novel,
                max_chapters=args.max_chapters,
                start_chapter=args.chapter,
                custom_selector=args.selector,
                delay=args.delay,
                overwrite=args.overwrite
            )
            print(f"\n🎉 Successfully crawled and saved {len(results)} chapters.")

        else:
            # Single chapter mode
            path, chapter = scraper.scrape_url(
                url=args.url,
                novel_slug=args.novel,
                chapter_number=args.chapter,
                custom_selector=args.selector,
                overwrite=args.overwrite
            )
            print(f"\n🎉 Chapter saved to {path} (Title: {chapter.title})")

    except ScraperError as err:
        print(f"\n❌ Scraper error: {err}", file=sys.stderr)
        sys.exit(1)
    finally:
        scraper.close()


if __name__ == "__main__":
    main()
