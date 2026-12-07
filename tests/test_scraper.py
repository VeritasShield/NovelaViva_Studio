"""
Unit and integration tests for the autonomous novel scraper domain.
"""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from bs4 import BeautifulSoup
import httpx

from scripts.scraping.client import HttpClient
from scripts.scraping.cleaner import ContentCleaner
from scripts.scraping.models import ExtractionError, RateLimitError, ScrapedChapter, ScraperHttpError
from scripts.scraping.strategies import GenericStrategy, NovelFullStrategy, StrategyRegistry
from scripts.scraping.writer import ChapterWriter
from scripts.scraper import NovelScraper


class TestScraperDomain(unittest.TestCase):
    """Test suite covering scraper client, cleaner, strategies, writer, and orchestrator."""

    def test_cleaner_strips_ads_scripts_and_normalizes_text(self):
        html = """
        <div class="content">
            <script>console.log("ad code");</script>
            <div class="ads">Click here to win a prize!</div>
            <h1>Chapter 1: The Beginning</h1>
            <p>Line one of the narrative.</p>
            <br>
            <p>Line two of the narrative.<div class="watermark">Scraped by Bot</div></p>
            <div class="advertisement">Another ad here</div>
            <p>If you find any errors ( Ads popup, ads redirect... ), Please let us know < report chapter > so we can fix it.</p>
        </div>
        """
        soup = BeautifulSoup(html, "html.parser")
        container = soup.select_one(".content")
        assert container is not None
        cleaned = ContentCleaner.clean_element(container)

        self.assertNotIn("console.log", cleaned)
        self.assertNotIn("Click here to win", cleaned)
        self.assertNotIn("Scraped by Bot", cleaned)
        self.assertNotIn("Another ad here", cleaned)
        self.assertNotIn("If you find any errors", cleaned)
        self.assertIn("Line one of the narrative.", cleaned)
        self.assertIn("Line two of the narrative.", cleaned)

    def test_generic_strategy_parses_content_and_navigation(self):
        html = """
        <!DOCTYPE html>
        <html>
        <head><title>Chapter 42: The Awakening</title></head>
        <body>
            <header><nav><a href="/">Home</a></nav></header>
            <article>
                <h1 class="chapter-title">Chapter 42: The Awakening</h1>
                <p>The dawn broke over the horizon as the warrior opened his eyes to a new world.</p>
                <p>He stood up and checked his spiritual core, finding it completely stabilized.</p>
            </article>
            <div class="nav-links">
                <a rel="prev" href="/novel/ch-41">« Previous Chapter</a>
                <a rel="next" href="/novel/ch-43">Next Chapter »</a>
            </div>
        </body>
        </html>
        """
        soup = BeautifulSoup(html, "html.parser")
        strategy = GenericStrategy()
        url = "https://novelhost.com/novel/ch-42"
        chapter = strategy.extract(soup, url)

        self.assertEqual(chapter.chapter_number, 42)
        self.assertIn("The dawn broke", chapter.content)
        self.assertEqual(chapter.next_url, "https://novelhost.com/novel/ch-43")
        self.assertEqual(chapter.prev_url, "https://novelhost.com/novel/ch-41")

    def test_novelfull_strategy_extraction(self):
        html = """
        <html>
        <body>
            <h2><span class="chr-title">Chapter 5: Underground Tunnel</span></h2>
            <div id="chr-content">
                <p>He began digging frantically with the bronze spade.</p>
                <p>Hours later, the tunnel reached the underground cavern.</p>
            </div>
            <a id="next_chap" href="chapter-6.html">Next</a>
        </body>
        </html>
        """
        soup = BeautifulSoup(html, "html.parser")
        strategy = NovelFullStrategy()
        self.assertTrue(strategy.can_handle("https://novelfull.com/novel-name/chapter-5.html"))

        chapter = strategy.extract(soup, "https://novelfull.com/novel-name/chapter-5.html")
        self.assertEqual(chapter.chapter_number, 5)
        self.assertIn("He began digging frantically", chapter.content)
        self.assertEqual(chapter.next_url, "https://novelfull.com/novel-name/chapter-6.html")

    def test_strategy_registry_domain_routing(self):
        registry = StrategyRegistry()
        strat_nf = registry.get_strategy("https://readnovelfull.com/novel/ch-1")
        self.assertIsInstance(strat_nf, NovelFullStrategy)

        strat_gen = registry.get_strategy("https://unknownnovelwebsite.org/story/page-1")
        self.assertIsInstance(strat_gen, GenericStrategy)

    def test_chapter_writer_atomic_write_and_overwrite_protection(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            writer = ChapterWriter(biblioteca_dir=Path(tmp_dir))
            novel_slug = "test_scraper_novel"
            chapter = ScrapedChapter(
                title="Chapter 1: The Start",
                content="This is the beginning of the journey.",
                chapter_number=1,
                next_url=None,
                prev_url=None,
                source_url="https://example.com/1"
            )

            # First save succeeds
            saved_path = writer.save_chapter(novel_slug, chapter, chapter_number=1)
            self.assertTrue(saved_path.exists())
            self.assertEqual(saved_path.name, "capitulo_1.txt")

            content = saved_path.read_text(encoding="utf-8")
            self.assertIn("Chapter 1: The Start", content)
            self.assertIn("This is the beginning of the journey.", content)

            # Duplicate save without overwrite flag raises FileExistsError
            with self.assertRaises(FileExistsError):
                writer.save_chapter(novel_slug, chapter, chapter_number=1, overwrite=False)

            # With overwrite=True succeeds
            updated_chapter = ScrapedChapter(
                title="Chapter 1: The Start (Revised)",
                content="Updated text content.",
                chapter_number=1,
                next_url=None,
                prev_url=None,
                source_url="https://example.com/1"
            )
            writer.save_chapter(novel_slug, updated_chapter, chapter_number=1, overwrite=True)
            self.assertIn("Updated text content.", saved_path.read_text(encoding="utf-8"))

    @patch("scripts.scraping.client.validar_url_externa", side_effect=lambda u, **kwargs: u)
    @patch("httpx.Client.stream")
    def test_client_handles_rate_limiting_and_retries(self, mock_stream, _mock_url_guard):
        def _make_stream_resp(status_code: int, body: str = "", headers: dict = None):
            resp = MagicMock(status_code=status_code, headers=headers or {}, encoding="utf-8", text=body)
            resp.iter_bytes.return_value = [body.encode("utf-8")] if body else []
            ctx = MagicMock()
            ctx.__enter__.return_value = resp
            ctx.__exit__.return_value = False
            return ctx

        # 1. Test 429 raises RateLimitError
        mock_stream.return_value = _make_stream_resp(429, headers={"Retry-After": "5"})

        client = HttpClient(timeout=5.0, default_delay=0.0, max_retries=1)
        with self.assertRaises(RateLimitError):
            client.get("https://example.com/ch1")

        # 2. Test transient 500 error retries and succeeds on 200
        mock_stream.side_effect = [
            _make_stream_resp(500, "Internal Server Error"),
            _make_stream_resp(200, "<html><body><article><p>Success!</p></article></body></html>"),
        ]

        html = client.get("https://example.com/retry-test")
        self.assertIn("Success!", html)

    @patch.object(HttpClient, "get")
    def test_scraper_crawl_flow(self, mock_get):
        ch1_html = """
        <html><body><article><h1>Chapter 1</h1><p>First chapter prose.</p></article>
        <a rel="next" href="https://example.com/ch2">Next</a></body></html>
        """
        ch2_html = """
        <html><body><article><h1>Chapter 2</h1><p>Second chapter prose.</p></article>
        <a rel="next" href="https://example.com/ch3">Next</a></body></html>
        """
        ch3_html = """
        <html><body><article><h1>Chapter 3</h1><p>Third chapter prose.</p></article>
        </body></html>
        """
        mock_get.side_effect = [ch1_html, ch2_html, ch3_html]

        with tempfile.TemporaryDirectory() as tmp_dir:
            scraper = NovelScraper(biblioteca_dir=Path(tmp_dir), default_delay=0.0)
            paths = scraper.scrape_crawl("https://example.com/ch1", "crawl_test_novel", max_chapters=3)

            self.assertEqual(len(paths), 3)
            self.assertTrue((Path(tmp_dir) / "crawl_test_novel" / "capitulos_crudos" / "capitulo_1.txt").exists())
            self.assertTrue((Path(tmp_dir) / "crawl_test_novel" / "capitulos_crudos" / "capitulo_2.txt").exists())
            self.assertTrue((Path(tmp_dir) / "crawl_test_novel" / "capitulos_crudos" / "capitulo_3.txt").exists())


if __name__ == "__main__":
    unittest.main()

