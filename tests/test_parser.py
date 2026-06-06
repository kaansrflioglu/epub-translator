"""
tests/test_parser.py
Unit tests for the EPUB Parser (Phase 1).
"""

import io
import zipfile
from pathlib import Path

import pytest

from src.epub_parser.parser import EpubParser
from src.models.schemas import BookDocument, EpubMetadata


# ---------------------------------------------------------------------------
# Helpers — build a minimal in-memory EPUB
# ---------------------------------------------------------------------------


def _build_minimal_epub(tmp_path: Path) -> Path:
    """Create a minimal valid EPUB 3 file for testing."""
    epub_path = tmp_path / "test_book.epub"

    chapter_html = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml">
<head><title>Chapter One</title></head>
<body>
  <h1>Chapter One</h1>
  <p>Hello <b>world</b>. This is a test paragraph.</p>
  <p>Second paragraph with some more text.</p>
</body>
</html>"""

    container_xml = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>"""

    opf_content = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Test Book</dc:title>
    <dc:creator>Test Author</dc:creator>
    <dc:language>en</dc:language>
    <dc:identifier id="uid">test-book-001</dc:identifier>
  </metadata>
  <manifest>
    <item id="chapter01" href="chapter01.xhtml" media-type="application/xhtml+xml"/>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
  </manifest>
  <spine toc="ncx">
    <itemref idref="chapter01"/>
  </spine>
</package>"""

    ncx_content = """<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head><meta name="dtb:uid" content="test-book-001"/></head>
  <docTitle><text>Test Book</text></docTitle>
  <navMap>
    <navPoint id="np1" playOrder="1">
      <navLabel><text>Chapter One</text></navLabel>
      <content src="chapter01.xhtml"/>
    </navPoint>
  </navMap>
</ncx>"""

    with zipfile.ZipFile(epub_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", container_xml)
        zf.writestr("OEBPS/content.opf", opf_content)
        zf.writestr("OEBPS/chapter01.xhtml", chapter_html)
        zf.writestr("OEBPS/toc.ncx", ncx_content)

    return epub_path


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestEpubParser:
    def test_parse_returns_book_document(self, tmp_path):
        epub_path = _build_minimal_epub(tmp_path)
        parser = EpubParser(epub_path)
        book = parser.parse()

        assert isinstance(book, BookDocument)
        assert book.book_id  # non-empty hash

    def test_metadata_extraction(self, tmp_path):
        epub_path = _build_minimal_epub(tmp_path)
        parser = EpubParser(epub_path)
        book = parser.parse()

        assert book.metadata.title == "Test Book"
        assert book.metadata.author == "Test Author"
        assert book.metadata.language == "en"

    def test_chapters_extracted(self, tmp_path):
        epub_path = _build_minimal_epub(tmp_path)
        parser = EpubParser(epub_path)
        book = parser.parse()

        assert len(book.chapters) >= 1

    def test_chapter_has_html(self, tmp_path):
        epub_path = _build_minimal_epub(tmp_path)
        parser = EpubParser(epub_path)
        book = parser.parse()

        chapter = book.chapters[0]
        assert "<p>" in chapter.html or "<h1>" in chapter.html

    def test_chapter_html_contains_text(self, tmp_path):
        epub_path = _build_minimal_epub(tmp_path)
        parser = EpubParser(epub_path)
        book = parser.parse()

        chapter = book.chapters[0]
        assert "Hello" in chapter.html or "Chapter" in chapter.html

    def test_file_not_found_raises(self):
        with pytest.raises(FileNotFoundError):
            EpubParser("/nonexistent/path/book.epub").parse()

    def test_source_path_stored(self, tmp_path):
        epub_path = _build_minimal_epub(tmp_path)
        parser = EpubParser(epub_path)
        book = parser.parse()

        assert str(epub_path.resolve()) == book.source_path

    def test_chapter_order(self, tmp_path):
        epub_path = _build_minimal_epub(tmp_path)
        parser = EpubParser(epub_path)
        book = parser.parse()

        # Chapters should be ordered by spine
        orders = [c.order for c in book.chapters]
        assert orders == sorted(orders)
