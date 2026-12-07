"""
NovelaViva Studio - Scraper Raw Chapter Persistence
===================================================
Manages destination directories in `biblioteca_novelas/<slug>/capitulos_crudos/`,
determining chapter indices, preventing accidental overwrites, and writing atomically.
"""

from pathlib import Path
import re
from typing import Optional, Set
from filelock import FileLock

from core.repositorio_io import escribir_texto_atomico
from core.seguridad_rutas import RutaInseguraError, resolver_ruta_segura, sanitizar_slug
from scripts.scraping.models import NovelDirectoryError, ScrapedChapter


class ChapterWriter:
    """Safely saves raw scraped chapters into the standard project library structure."""

    def __init__(self, biblioteca_dir: Optional[Path] = None) -> None:
        self.biblioteca_dir = (biblioteca_dir or Path("biblioteca_novelas")).resolve()

    def get_raw_directory(self, novel_slug: str, auto_create: bool = True) -> Path:
        """Resolves and validates the raw chapters directory for a novel."""
        try:
            slug_clean = sanitizar_slug(novel_slug)
            target_dir = resolver_ruta_segura(self.biblioteca_dir, slug_clean, "capitulos_crudos")
        except RutaInseguraError as err:
            raise NovelDirectoryError(f"Invalid novel slug or path traversal detected: '{novel_slug}'") from err

        if auto_create:
            target_dir.mkdir(parents=True, exist_ok=True)
        elif not target_dir.exists():
            raise NovelDirectoryError(f"Directory does not exist: {target_dir}")

        return target_dir

    def get_existing_indices(self, raw_dir: Path) -> Set[int]:
        """Scans capitulos_crudos for existing capitulo_{n}.txt files and extracts their indices."""
        indices: Set[int] = set()
        if not raw_dir.exists():
            return indices

        for p in raw_dir.glob("capitulo_*.txt"):
            m = re.search(r"capitulo_(\d+)\.txt$", p.name)
            if m:
                indices.add(int(m.group(1)))
        return indices

    def next_available_index(self, raw_dir: Path) -> int:
        """Determines the next sequential chapter index."""
        existing = self.get_existing_indices(raw_dir)
        return max(existing) + 1 if existing else 1

    def save_chapter(
        self,
        novel_slug: str,
        chapter: ScrapedChapter,
        chapter_number: Optional[int] = None,
        overwrite: bool = False
    ) -> Path:
        """
        Saves a ScrapedChapter as capitulo_{n}.txt using FileLock + unique atomic replacement.
        """
        raw_dir = self.get_raw_directory(novel_slug, auto_create=True)
        index = chapter_number if chapter_number is not None else (chapter.chapter_number or self.next_available_index(raw_dir))
        file_path = raw_dir / f"capitulo_{index}.txt"
        lock_path = raw_dir / f"capitulo_{index}.txt.lock"

        header = f"{chapter.title}\n\n" if chapter.title and not chapter.content.startswith(chapter.title) else ""
        full_text = f"{header}{chapter.content}".strip() + "\n"

        with FileLock(str(lock_path), timeout=10.0):
            if file_path.exists() and not overwrite:
                raise FileExistsError(f"File already exists: {file_path}. Use --overwrite to replace.")
            escribir_texto_atomico(file_path, full_text, lock_path=None)

        return file_path

