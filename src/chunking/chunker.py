"""
src/chunking/chunker.py
Phase 3 — Chunking Engine

Groups extracted TextNodes into translation-ready Chunks.
Target: 1500–3000 tokens per chunk, never splitting paragraphs.
"""

from __future__ import annotations

import logging
import uuid
from typing import Iterator

from src.models.schemas import Chunk, TextNode, TranslationStatus

logger = logging.getLogger(__name__)

# Average English characters per token (GPT-style estimate)
_CHARS_PER_TOKEN: float = 4.0


def _estimate_tokens(text: str) -> int:
    """Simple character-based token estimator."""
    return max(1, int(len(text) / _CHARS_PER_TOKEN))


class ChunkManager:
    """
    Splits a list of TextNodes into Chunks that fit within the model's
    context window.

    Rules:
    - Minimum chunk size: ``min_tokens`` (default 1500)
    - Maximum chunk size: ``max_tokens`` (default 3000)
    - Never split a TextNode (paragraph / dialogue / heading).
    - If a single TextNode exceeds ``max_tokens``, it becomes its own chunk
      (the model will handle it as best it can).

    Usage::

        manager = ChunkManager(book_id="abc123")
        chunks = manager.create_chunks(nodes)
    """

    def __init__(
        self,
        book_id: str,
        min_tokens: int = 1500,
        max_tokens: int = 3000,
    ) -> None:
        self.book_id = book_id
        self.min_tokens = min_tokens
        self.max_tokens = max_tokens

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def create_chunks(self, nodes: list[TextNode]) -> list[Chunk]:
        """
        Convert a flat list of TextNodes into an ordered list of Chunks.
        Nodes from different chapters are kept in separate chunks.
        """
        if not nodes:
            return []

        chunks: list[Chunk] = []
        # Group nodes by chapter to avoid cross-chapter chunks
        chapter_groups = self._group_by_chapter(nodes)

        for chapter_id, chapter_nodes in chapter_groups.items():
            chunks.extend(self._chunk_chapter(chapter_id, chapter_nodes))

        logger.info(
            "Created %d chunk(s) from %d node(s) for book '%s'",
            len(chunks),
            len(nodes),
            self.book_id,
        )
        return chunks

    def estimate_tokens(self, text: str) -> int:
        """Public token estimator."""
        return _estimate_tokens(text)

    def merge_small_sections(self, chunks: list[Chunk]) -> list[Chunk]:
        """
        Post-process: merge consecutive chunks from the same chapter
        that are both under min_tokens if their combined size is <= max_tokens.
        """
        if len(chunks) <= 1:
            return chunks

        merged: list[Chunk] = []
        current = chunks[0]

        for nxt in chunks[1:]:
            if (
                current.chapter_id == nxt.chapter_id
                and current.estimated_tokens < self.min_tokens
                and current.estimated_tokens + nxt.estimated_tokens <= self.max_tokens
            ):
                # Merge nxt into current
                current = Chunk(
                    chunk_id=current.chunk_id,
                    chapter_id=current.chapter_id,
                    book_id=self.book_id,
                    nodes=current.nodes + nxt.nodes,
                    estimated_tokens=current.estimated_tokens + nxt.estimated_tokens,
                    status=TranslationStatus.PENDING,
                )
            else:
                merged.append(current)
                current = nxt

        merged.append(current)
        logger.debug("After merge_small_sections: %d chunk(s)", len(merged))
        return merged

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _group_by_chapter(
        self, nodes: list[TextNode]
    ) -> dict[str, list[TextNode]]:
        """Preserve order while grouping nodes by chapter_id."""
        groups: dict[str, list[TextNode]] = {}
        for node in nodes:
            groups.setdefault(node.chapter_id, []).append(node)
        return groups

    def _chunk_chapter(
        self, chapter_id: str, nodes: list[TextNode]
    ) -> list[Chunk]:
        """Greedily fill chunks up to max_tokens for a single chapter."""
        chunks: list[Chunk] = []
        current_nodes: list[TextNode] = []
        current_tokens = 0

        for node in nodes:
            node_tokens = _estimate_tokens(node.text)

            # If this single node exceeds max, flush current and make solo chunk
            if node_tokens > self.max_tokens:
                if current_nodes:
                    chunks.append(self._make_chunk(chapter_id, current_nodes, current_tokens))
                    current_nodes, current_tokens = [], 0
                chunks.append(self._make_chunk(chapter_id, [node], node_tokens))
                continue

            # Would adding this node overflow the chunk?
            if current_tokens + node_tokens > self.max_tokens and current_nodes:
                chunks.append(self._make_chunk(chapter_id, current_nodes, current_tokens))
                current_nodes, current_tokens = [], 0

            current_nodes.append(node)
            current_tokens += node_tokens

        # Flush remaining nodes
        if current_nodes:
            chunks.append(self._make_chunk(chapter_id, current_nodes, current_tokens))

        return chunks

    def _make_chunk(
        self, chapter_id: str, nodes: list[TextNode], tokens: int
    ) -> Chunk:
        import hashlib
        node_ids_str = ",".join(str(n.node_id) for n in nodes)
        chunk_id = hashlib.sha1(f"{self.book_id}:{chapter_id}:{node_ids_str}".encode()).hexdigest()[:12]
        return Chunk(
            chunk_id=chunk_id,
            chapter_id=chapter_id,
            book_id=self.book_id,
            nodes=list(nodes),
            estimated_tokens=tokens,
            status=TranslationStatus.PENDING,
        )
