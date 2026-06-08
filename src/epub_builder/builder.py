"""
src/epub_builder/builder.py
Phase 6 & 9 — EPUB Builder + Quality Assurance

Reconstructs a valid EPUB file from the translated chapters.
Preserves metadata, TOC, images, and CSS from the original EPUB.
"""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

import ebooklib
from ebooklib import epub
import warnings
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

from src.models.schemas import BookDocument, Chapter

logger = logging.getLogger(__name__)


class QualityIssue:
    """Represents a single QA finding."""

    def __init__(self, severity: str, chapter_id: str, message: str) -> None:
        self.severity = severity  # "error" | "warning"
        self.chapter_id = chapter_id
        self.message = message

    def __repr__(self) -> str:
        return f"[{self.severity.upper()}] {self.chapter_id}: {self.message}"


class QualityChecker:
    """
    Phase 9 — validates translated chapters before EPUB assembly.

    Checks:
    - No empty translations
    - No broken HTML tags
    - Translation length ratio within acceptable bounds
    - No malformed XHTML
    """

    def __init__(
        self,
        min_ratio: float = 0.4,
        max_ratio: float = 3.5,
    ) -> None:
        self.min_ratio = min_ratio
        self.max_ratio = max_ratio

    def check_chapter(
        self, original_html: str, translated_html: str, chapter_id: str
    ) -> list[QualityIssue]:
        issues: list[QualityIssue] = []

        orig_text = self._extract_text(original_html)
        trans_text = self._extract_text(translated_html)

        # 1. Empty translation
        if not trans_text.strip():
            issues.append(
                QualityIssue("error", chapter_id, "Translation is completely empty")
            )
            return issues  # No point checking further

        # 2. Length ratio
        if orig_text:
            ratio = len(trans_text) / len(orig_text)
            if ratio < self.min_ratio:
                issues.append(
                    QualityIssue(
                        "warning",
                        chapter_id,
                        f"Translation too short (ratio={ratio:.2f}, min={self.min_ratio})",
                    )
                )
            elif ratio > self.max_ratio:
                issues.append(
                    QualityIssue(
                        "warning",
                        chapter_id,
                        f"Translation suspiciously long (ratio={ratio:.2f}, max={self.max_ratio})",
                    )
                )

        # 3. Unclosed HTML tags
        unclosed = self._find_unclosed_tags(translated_html)
        if unclosed:
            issues.append(
                QualityIssue(
                    "error",
                    chapter_id,
                    f"Possible unclosed tags: {unclosed}",
                )
            )

        # 4. Check for [N] markers that weren't replaced (model failure)
        remaining_markers = re.findall(r"\[\d+\]", trans_text)
        if remaining_markers:
            issues.append(
                QualityIssue(
                    "warning",
                    chapter_id,
                    f"Untranslated node markers found: {remaining_markers[:5]}",
                )
            )

        return issues

    @staticmethod
    def _extract_text(html: str) -> str:
        soup = BeautifulSoup(html, "lxml")
        return soup.get_text()

    @staticmethod
    def _find_unclosed_tags(html: str) -> list[str]:
        """Simple heuristic check for unclosed tags."""
        open_tags = re.findall(r"<([a-zA-Z][a-zA-Z0-9]*)[^/]*>", html)
        close_tags = re.findall(r"</([a-zA-Z][a-zA-Z0-9]*)>", html)
        self_closing = {"br", "hr", "img", "input", "meta", "link", "area", "base"}

        open_count: dict[str, int] = {}
        for tag in open_tags:
            t = tag.lower()
            if t not in self_closing:
                open_count[t] = open_count.get(t, 0) + 1
        for tag in close_tags:
            t = tag.lower()
            if t in open_count:
                open_count[t] -= 1

        return [t for t, count in open_count.items() if count > 0]


class EpubBuilder:
    """
    Assembles a translated EPUB from a BookDocument with updated chapter HTML.

    Usage::

        builder = EpubBuilder(original_epub_path="input.epub")
        output_path = builder.build(book, translated_chapters, output_dir="output/")
    """

    def __init__(
        self,
        original_epub_path: str | Path,
        run_qa: bool = True,
    ) -> None:
        self.original_path = Path(original_epub_path)
        self.run_qa = run_qa
        self._qa = QualityChecker()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build(
        self,
        book: BookDocument,
        translated_chapters: dict[str, str],  # chapter_id -> new HTML
        output_dir: str | Path = "output",
    ) -> Path:
        """
        Build and write the translated EPUB.

        Args:
            book: The original BookDocument (metadata, chapter list).
            translated_chapters: Mapping of chapter_id to translated HTML string.
            output_dir: Directory to write the output EPUB.

        Returns:
            Path to the generated EPUB file.
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # Load the original EPUB to preserve all non-text items
        original_book = epub.read_epub(str(self.original_path))

        # Sanitize TOC to assign missing UIDs before writing
        self._sanitize_toc(original_book.toc)

        # QA pass
        qa_issues: list[QualityIssue] = []
        for chapter in book.chapters:
            if chapter.chapter_id in translated_chapters:
                issues = self._qa.check_chapter(
                    original_html=chapter.html,
                    translated_html=translated_chapters[chapter.chapter_id],
                    chapter_id=chapter.chapter_id,
                )
                qa_issues.extend(issues)

        if qa_issues:
            errors = [i for i in qa_issues if i.severity == "error"]
            warnings = [i for i in qa_issues if i.severity == "warning"]
            logger.warning(
                "QA: %d error(s), %d warning(s) found",
                len(errors),
                len(warnings),
            )
            for issue in qa_issues:
                logger.warning("  %s", issue)

        # Inject translations into the original book items
        self._inject_translations(original_book, translated_chapters)

        # Update language metadata
        original_book.set_language(book.metadata.language or "tr")

        # Write output
        stem = self.original_path.stem
        output_path = output_dir / f"{stem}_translated.epub"
        epub.write_epub(str(output_path), original_book)

        logger.info("EPUB written: %s", output_path)
        return output_path

    def inject_translation(
        self, chapter: Chapter, translated_html: str
    ) -> str:
        """
        Validate and clean translated HTML before injection.
        Ensures the XHTML is well-formed.
        """
        try:
            soup = BeautifulSoup(translated_html, "lxml")
            return str(soup)
        except Exception as exc:
            logger.warning(
                "HTML cleanup failed for chapter '%s': %s — using raw",
                chapter.chapter_id,
                exc,
            )
            return translated_html

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _sanitize_toc(self, toc_list: list, counter: list[int] | None = None) -> None:
        """Recursively ensure all Link objects in the TOC have a valid, non-None uid."""
        if counter is None:
            counter = [0]

        from ebooklib.epub import Link

        for item in toc_list:
            if isinstance(item, Link):
                if not item.uid:
                    counter[0] += 1
                    item.uid = f"nav_link_{counter[0]}"
            elif isinstance(item, tuple) and len(item) == 2:
                # Typically (Section, sub_toc)
                _, sub_toc = item
                if isinstance(sub_toc, (list, tuple)):
                    self._sanitize_toc(sub_toc, counter)
            elif isinstance(item, list):
                self._sanitize_toc(item, counter)

    def _inject_translations(
        self,
        original_book: epub.EpubBook,
        translated_chapters: dict[str, str],
    ) -> None:
        """Replace the content of matching items in the EpubBook."""
        for item in original_book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
            item_id = item.get_id()
            if item_id in translated_chapters:
                new_html = translated_chapters[item_id]
                item.set_content(new_html.encode("utf-8"))
                logger.debug("Injected translation for item: %s", item_id)
