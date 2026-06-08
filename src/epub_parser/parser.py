"""
src/epub_parser/parser.py
Phase 1 — EPUB Parser

Loads an EPUB file and extracts chapters with their HTML content intact.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import ebooklib
from ebooklib import epub
import warnings
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

from src.models.schemas import BookDocument, Chapter, EpubMetadata

logger = logging.getLogger(__name__)


class EpubParser:
    """
    Parses an EPUB file and produces a BookDocument.

    Usage::

        parser = EpubParser("my_book.epub")
        book = parser.parse()
    """

    # EPUB media types that contain readable text
    _TEXT_TYPES = {ebooklib.ITEM_DOCUMENT}

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"EPUB not found: {self.path}")
        self._book: epub.EpubBook | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def parse(self) -> BookDocument:
        """Load the EPUB and return a fully populated BookDocument."""
        logger.info("Loading EPUB: %s", self.path)
        self._book = epub.read_epub(str(self.path), options={"ignore_ncx": True})

        metadata = self.extract_metadata()
        chapters = self.extract_documents()

        book_id = self._make_book_id(str(self.path))

        doc = BookDocument(
            book_id=book_id,
            source_path=str(self.path.resolve()),
            metadata=metadata,
            chapters=chapters,
        )
        logger.info(
            "Parsed book '%s' — %d chapter(s)",
            metadata.title or self.path.stem,
            len(chapters),
        )
        return doc

    def extract_metadata(self) -> EpubMetadata:
        """Extract Dublin Core metadata from the EPUB."""
        if self._book is None:
            raise RuntimeError("Call parse() first or load_epub().")
        b = self._book

        def _get(field: str) -> str:
            value = b.get_metadata("DC", field)
            if value:
                return str(value[0][0]).strip()
            return ""

        return EpubMetadata(
            title=_get("title"),
            author=_get("creator"),
            language=_get("language"),
            identifier=_get("identifier"),
            publisher=_get("publisher"),
            description=_get("description"),
        )

    def extract_documents(self) -> list[Chapter]:
        """
        Extract all XHTML documents from the EPUB in reading order.

        Returns a list of Chapter objects with raw HTML preserved.
        """
        if self._book is None:
            raise RuntimeError("Call parse() first.")

        # Build reading-order map from spine
        spine_ids: list[str] = [item_id for item_id, _ in self._book.spine]

        items_by_id: dict[str, epub.EpubItem] = {
            item.get_id(): item
            for item in self._book.get_items_of_type(ebooklib.ITEM_DOCUMENT)
        }

        chapters: list[Chapter] = []
        order = 0

        # Walk spine first (reading order)
        seen_ids: set[str] = set()
        for item_id in spine_ids:
            item = items_by_id.get(item_id)
            if item is None:
                continue
            chapter = self._item_to_chapter(item, order)
            if chapter:
                chapters.append(chapter)
                seen_ids.add(item_id)
                order += 1

        # Include any documents NOT in spine (e.g. cover, toc pages)
        for item_id, item in items_by_id.items():
            if item_id not in seen_ids:
                chapter = self._item_to_chapter(item, order)
                if chapter:
                    chapters.append(chapter)
                    order += 1

        return chapters

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _item_to_chapter(
        self, item: epub.EpubItem, order: int
    ) -> Chapter | None:
        """Convert an EpubItem to a Chapter, returning None on failure."""
        try:
            raw = item.get_content()
            if not raw:
                return None

            html = raw.decode("utf-8", errors="replace")

            # Validate it contains some text
            soup = BeautifulSoup(html, "lxml")
            body = soup.find("body")
            if body and not body.get_text(strip=True):
                logger.debug("Skipping empty document: %s", item.get_name())
                return None

            title = self._extract_title(soup)

            return Chapter(
                chapter_id=item.get_id(),
                title=title,
                file_name=item.get_name(),
                html=html,
                order=order,
            )
        except Exception as exc:
            logger.warning(
                "Failed to parse item '%s': %s", item.get_name(), exc
            )
            return None

    @staticmethod
    def _extract_title(soup: BeautifulSoup) -> str:
        """Best-effort extraction of a human-readable title."""
        # Try <title> tag
        title_tag = soup.find("title")
        if title_tag and title_tag.text.strip():
            return title_tag.text.strip()
        # Try first heading
        for tag in ("h1", "h2", "h3"):
            heading = soup.find(tag)
            if heading and heading.text.strip():
                return heading.text.strip()
        return ""

    @staticmethod
    def _make_book_id(path: str) -> str:
        """Derive a stable ID from the file path."""
        return hashlib.sha1(path.encode()).hexdigest()[:12]
