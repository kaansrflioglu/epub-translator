"""
src/extractor/extractor.py
Phase 2 — Content Extractor

Traverses the HTML of each chapter and extracts translatable text nodes
while preserving the full HTML structure for later re-injection.
"""

from __future__ import annotations

import logging
from typing import Callable

import warnings
from bs4 import BeautifulSoup, NavigableString, Tag, XMLParsedAsHTMLWarning
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

from src.models.schemas import Chapter, TextNode

logger = logging.getLogger(__name__)

# Tags whose text content should NOT be translated
_SKIP_TAGS: frozenset[str] = frozenset(
    {
        "script",
        "style",
        "code",
        "pre",
        "meta",
        "link",
        "head",
        "noscript",
        "svg",
        "math",
    }
)

# Inline tags — their text belongs to the parent paragraph
_INLINE_TAGS: frozenset[str] = frozenset(
    {
        "a",
        "abbr",
        "acronym",
        "b",
        "bdi",
        "bdo",
        "cite",
        "dfn",
        "em",
        "i",
        "kbd",
        "mark",
        "q",
        "rp",
        "rt",
        "ruby",
        "s",
        "samp",
        "small",
        "span",
        "strong",
        "sub",
        "sup",
        "time",
        "u",
        "var",
        "wbr",
    }
)


class ContentExtractor:
    """
    Extracts text nodes from an HTML chapter while recording
    positional information for re-injection after translation.

    Usage::

        extractor = ContentExtractor()
        nodes = extractor.extract(chapter)
        # ... translate nodes ...
        new_html = extractor.inject(chapter, nodes)
    """

    def __init__(
        self,
        skip_tags: frozenset[str] | None = None,
        min_text_length: int = 2,
    ) -> None:
        self._skip_tags = skip_tags if skip_tags is not None else _SKIP_TAGS
        self._min_length = min_text_length

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract(self, chapter: Chapter) -> list[TextNode]:
        """
        Parse the chapter HTML and return a list of TextNode objects,
        each representing one translatable text segment.
        """
        soup = BeautifulSoup(chapter.html, "lxml")
        nodes: list[TextNode] = []
        counter = [0]  # mutable for nested function

        def _visit(tag: Tag, ancestors: list[str]) -> None:
            tag_name = tag.name if tag.name else ""

            # Skip non-content tags entirely
            if tag_name in self._skip_tags:
                return

            new_ancestors = ancestors + [tag_name] if tag_name else ancestors

            for child in tag.children:
                if isinstance(child, NavigableString):
                    text = str(child).strip()
                    if len(text) >= self._min_length and not text.isspace():
                        counter[0] += 1
                        xpath = " > ".join(a for a in new_ancestors if a)
                        nodes.append(
                            TextNode(
                                node_id=counter[0],
                                chapter_id=chapter.chapter_id,
                                xpath=xpath,
                                text=text,
                            )
                        )
                elif isinstance(child, Tag):
                    _visit(child, new_ancestors)

        body = soup.find("body")
        root = body if body else soup
        _visit(root, [])  # type: ignore[arg-type]

        logger.debug(
            "Chapter '%s': extracted %d text nodes",
            chapter.chapter_id,
            len(nodes),
        )
        return nodes

    def inject(self, chapter: Chapter, nodes: list[TextNode]) -> str:
        """
        Re-inject translated text back into the chapter HTML.

        For each TextNode that has a ``translated_text``, the original
        text string inside the HTML is replaced.  Nodes without a
        translation are left as-is.

        Returns the modified HTML as a string.
        """
        soup = BeautifulSoup(chapter.html, "lxml")

        # Build a lookup: original_text -> translated_text
        # We track a sequential index so repeated identical strings are
        # replaced in order.
        replacements: list[tuple[str, str]] = [
            (n.text, n.translated_text or n.text)
            for n in nodes
            if n.translated_text
        ]

        # Walk NavigableStrings and replace in order
        replacement_iter = iter(replacements)
        current: tuple[str, str] | None = next(replacement_iter, None)

        def _inject_visit(tag: Tag) -> None:
            nonlocal current
            if tag.name in self._skip_tags:
                return
            children = list(tag.children)
            for child in children:
                if current is None:
                    break
                if isinstance(child, NavigableString):
                    text = str(child).strip()
                    if len(text) >= self._min_length and not text.isspace():
                        orig, translated = current
                        if text == orig:
                            child.replace_with(
                                NavigableString(str(child).replace(orig, translated, 1))
                            )
                            current = next(replacement_iter, None)
                elif isinstance(child, Tag):
                    _inject_visit(child)

        body = soup.find("body")
        root = body if body else soup
        _inject_visit(root)  # type: ignore[arg-type]

        return str(soup)
