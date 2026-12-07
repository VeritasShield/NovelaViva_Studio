"""
NovelaViva Studio - Scraper DOM Cleaner & Noise Purger
======================================================
Strips scripts, styles, advertising containers, navigation widgets, and boilerplate
disclaimers, normalizing extracted text into clean paragraphs for the compiler.
"""

import re
from typing import List, Set
from bs4 import BeautifulSoup, Tag


class ContentCleaner:
    """Specialized DOM sanitizer and textual noise cleaner for web novel chapters."""

    DISALLOWED_TAGS: Set[str] = {
        "script", "style", "nav", "header", "footer", "aside",
        "iframe", "form", "svg", "canvas", "button", "noscript"
    }

    DISALLOWED_SELECTORS: List[str] = [
        ".ads", ".adsbox", ".ad-container", ".advertisement",
        "#div-gpt-ad", ".google-auto-placed", ".watermark",
        ".chapter-nav", ".nav-links", ".btn-group", ".chapter-actions",
        ".sharedaddy", ".jp-relatedposts", ".comments-area",
        ".sidebar", ".widget", ".post-meta", ".entry-meta"
    ]

    RESIDUAL_PATTERNS: List[re.Pattern] = [
        re.compile(r"If you find any errors\b[^\n]*", re.IGNORECASE),
        re.compile(r"<\s*report chapter\s*>", re.IGNORECASE),
        re.compile(r"Ads popup,?\s*ads redirect[^\n]*", re.IGNORECASE),
        re.compile(r"Please let us know[^\n]*", re.IGNORECASE),
        re.compile(r"Download our app[^\n]*", re.IGNORECASE),
        re.compile(r"Read (?:latest|more) (?:chapters )?at [^\n]*", re.IGNORECASE),
        re.compile(r"Visit [a-zA-Z0-9.-]+\s*(?:for\s+more\s+chapters)?[^\n]*", re.IGNORECASE),
        re.compile(r"Translator:\s*[^\n]+", re.IGNORECASE),
        re.compile(r"Editor:\s*[^\n]+", re.IGNORECASE),
    ]

    @classmethod
    def clean_element(cls, container: Tag) -> str:
        """
        Strips unwanted child elements from container and returns sanitized paragraph text.
        """
        # 1. Remove non-content tags
        for tag_name in cls.DISALLOWED_TAGS:
            for el in container.find_all(tag_name):
                el.decompose()

        # 2. Remove ads, navigation and boilerplate by CSS selector
        for selector in cls.DISALLOWED_SELECTORS:
            for el in container.select(selector):
                el.decompose()

        # 3. Replace <br> and <p> with newlines to preserve paragraph boundaries
        for br in container.find_all("br"):
            br.replace_with("\n")

        for p in container.find_all(["p", "div"]):
            p.append("\n\n")

        raw_text = container.get_text()
        return cls.normalize_text(raw_text)

    @classmethod
    def normalize_text(cls, text: str) -> str:
        """
        Normalizes line endings, cleans non-breaking spaces, purges residual scraper noise,
        and ensures uniform double-newline paragraph spacing.
        """
        if not text:
            return ""

        # Normalization
        cleaned = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")

        # Remove known residual patterns
        for pattern in cls.RESIDUAL_PATTERNS:
            cleaned = pattern.sub("", cleaned)

        # Collapse excess empty lines
        lines = [line.strip() for line in cleaned.split("\n")]
        paragraphs: List[str] = []
        current_p: List[str] = []

        for line in lines:
            if line:
                current_p.append(line)
            elif current_p:
                paragraphs.append(" ".join(current_p))
                current_p = []

        if current_p:
            paragraphs.append(" ".join(current_p))

        return "\n\n".join(paragraphs).strip()

