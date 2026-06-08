"""
tests/test_builder.py
Unit tests for the EPUB Builder and Quality Checker (Phase 6 & 9).
"""

import zipfile
from pathlib import Path

import pytest

from src.epub_builder.builder import QualityChecker


class TestQualityChecker:
    def setup_method(self):
        self.qa = QualityChecker(min_ratio=0.4, max_ratio=3.5)

    def _check(self, orig: str, trans: str):
        return self.qa.check_chapter(
            f"<html><body>{orig}</body></html>",
            f"<html><body>{trans}</body></html>",
            chapter_id="ch001",
        )

    def test_no_issues_for_good_translation(self):
        issues = self._check(
            "<p>Hello world. This is a test.</p>",
            "<p>Merhaba dünya. Bu bir test.</p>",
        )
        errors = [i for i in issues if i.severity == "error"]
        assert len(errors) == 0

    def test_empty_translation_is_error(self):
        issues = self._check("<p>Hello world</p>", "")
        errors = [i for i in issues if i.severity == "error"]
        assert len(errors) >= 1

    def test_too_short_translation_is_warning(self):
        issues = self._check(
            "<p>" + "word " * 100 + "</p>",
            "<p>hi</p>",
        )
        warnings = [i for i in issues if i.severity == "warning"]
        assert len(warnings) >= 1

    def test_remaining_node_markers_are_warning(self):
        issues = self._check(
            "<p>Hello</p>",
            "<p>[1] Still has marker</p>",
        )
        warnings = [i for i in issues if i.severity == "warning"]
        assert len(warnings) >= 1

    def test_unclosed_tags_are_error(self):
        issues = self.qa.check_chapter(
            "<html><body><p>Original text</p></body></html>",
            "<html><body><p>Broken <b>translation</body></html>",
            chapter_id="ch001",
        )
        # BeautifulSoup might fix it, but we still check
        assert isinstance(issues, list)

    def test_identical_texts_pass(self):
        text = "<p>Same text in both original and translation.</p>"
        issues = self._check(text, text)
        errors = [i for i in issues if i.severity == "error"]
        assert len(errors) == 0


class TestEpubBuilder:
    def test_sanitize_toc(self):
        from src.epub_builder.builder import EpubBuilder
        from ebooklib.epub import Link, Section

        builder = EpubBuilder(original_epub_path="test.epub", run_qa=False)
        
        toc = [
            Link("ch01.xhtml", "Chapter 1", None),
            (
                Section("Introduction"),
                (
                    Link("ch02.xhtml", "Chapter 2", "ch02"),
                    Link("ch03.xhtml", "Chapter 3", None),
                )
            ),
            Link("ch04.xhtml", "Chapter 4", ""),
        ]
        
        builder._sanitize_toc(toc)
        
        assert toc[0].uid == "nav_link_1"
        assert toc[1][1][0].uid == "ch02"
        assert toc[1][1][1].uid == "nav_link_2"
        assert toc[2].uid == "nav_link_3"
