"""
tests/test_extractor.py
Unit tests for the Content Extractor (Phase 2).
"""

import pytest

from src.extractor.extractor import ContentExtractor
from src.models.schemas import Chapter, TextNode


def _make_chapter(html: str, chapter_id: str = "ch001") -> Chapter:
    return Chapter(
        chapter_id=chapter_id,
        title="Test Chapter",
        file_name="chapter01.xhtml",
        html=html,
        order=0,
    )


class TestContentExtractor:
    def setup_method(self):
        self.extractor = ContentExtractor()

    def test_basic_text_extraction(self):
        chapter = _make_chapter(
            "<html><body><p>Hello world</p></body></html>"
        )
        nodes = self.extractor.extract(chapter)
        texts = [n.text for n in nodes]
        assert "Hello world" in texts

    def test_inline_tags_extracted(self):
        chapter = _make_chapter(
            "<html><body><p>Hello <b>world</b></p></body></html>"
        )
        nodes = self.extractor.extract(chapter)
        texts = [n.text for n in nodes]
        assert "Hello" in texts
        assert "world" in texts

    def test_script_skipped(self):
        chapter = _make_chapter(
            "<html><body><script>var x=1;</script><p>Real text</p></body></html>"
        )
        nodes = self.extractor.extract(chapter)
        texts = [n.text for n in nodes]
        assert "var x=1;" not in texts
        assert "Real text" in texts

    def test_style_skipped(self):
        chapter = _make_chapter(
            "<html><body><style>body{color:red}</style><p>Visible</p></body></html>"
        )
        nodes = self.extractor.extract(chapter)
        texts = [n.text for n in nodes]
        assert "body{color:red}" not in texts
        assert "Visible" in texts

    def test_short_text_filtered(self):
        """Texts shorter than min_text_length should be excluded."""
        chapter = _make_chapter(
            "<html><body><p>A</p><p>Long enough text</p></body></html>"
        )
        extractor = ContentExtractor(min_text_length=5)
        nodes = extractor.extract(chapter)
        texts = [n.text for n in nodes]
        assert "A" not in texts
        assert "Long enough text" in texts

    def test_node_ids_are_unique(self):
        chapter = _make_chapter(
            "<html><body><p>Para one</p><p>Para two</p></body></html>"
        )
        nodes = self.extractor.extract(chapter)
        ids = [n.node_id for n in nodes]
        assert len(ids) == len(set(ids))

    def test_chapter_id_propagated(self):
        chapter = _make_chapter(
            "<html><body><p>Some text</p></body></html>", chapter_id="chXYZ"
        )
        nodes = self.extractor.extract(chapter)
        assert all(n.chapter_id == "chXYZ" for n in nodes)

    def test_inject_restores_html(self):
        html = "<html><body><p>Hello world</p></body></html>"
        chapter = _make_chapter(html)
        nodes = self.extractor.extract(chapter)

        # Simulate translation
        for node in nodes:
            node.translated_text = node.text.upper()

        new_html = self.extractor.inject(chapter, nodes)
        assert "HELLO WORLD" in new_html

    def test_inject_preserves_tags(self):
        html = "<html><body><p>Hello <b>world</b></p></body></html>"
        chapter = _make_chapter(html)
        nodes = self.extractor.extract(chapter)
        for node in nodes:
            node.translated_text = node.text

        new_html = self.extractor.inject(chapter, nodes)
        assert "<b>" in new_html

    def test_empty_chapter_returns_no_nodes(self):
        chapter = _make_chapter("<html><body></body></html>")
        nodes = self.extractor.extract(chapter)
        assert nodes == []
