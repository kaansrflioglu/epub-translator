"""
tests/test_chunker.py
Unit tests for the Chunking Engine (Phase 3).
"""

import pytest

from src.chunking.chunker import ChunkManager, _estimate_tokens
from src.models.schemas import TextNode, TranslationStatus


def _make_node(node_id: int, text: str, chapter_id: str = "ch001") -> TextNode:
    return TextNode(node_id=node_id, chapter_id=chapter_id, text=text)


class TestTokenEstimator:
    def test_empty_string(self):
        assert _estimate_tokens("") == 1  # minimum 1

    def test_short_text(self):
        tokens = _estimate_tokens("Hello world")
        assert tokens >= 1

    def test_longer_text_more_tokens(self):
        short = _estimate_tokens("Hi")
        long = _estimate_tokens("A" * 1000)
        assert long > short


class TestChunkManager:
    def setup_method(self):
        self.manager = ChunkManager(book_id="testbook", min_tokens=10, max_tokens=50)

    def test_empty_nodes(self):
        chunks = self.manager.create_chunks([])
        assert chunks == []

    def test_single_node_creates_one_chunk(self):
        nodes = [_make_node(1, "Short text")]
        chunks = self.manager.create_chunks(nodes)
        assert len(chunks) == 1
        assert chunks[0].nodes[0].node_id == 1

    def test_chunk_does_not_exceed_max_tokens(self):
        # Create many small nodes
        nodes = [_make_node(i, "word " * 3, "ch001") for i in range(50)]
        manager = ChunkManager(book_id="book", min_tokens=5, max_tokens=20)
        chunks = manager.create_chunks(nodes)
        for chunk in chunks:
            assert chunk.estimated_tokens <= 20

    def test_different_chapters_split(self):
        nodes = [
            _make_node(1, "Chapter 1 text", chapter_id="ch001"),
            _make_node(2, "Chapter 2 text", chapter_id="ch002"),
        ]
        chunks = self.manager.create_chunks(nodes)
        chapter_ids = {c.chapter_id for c in chunks}
        assert "ch001" in chapter_ids
        assert "ch002" in chapter_ids

    def test_chunk_ids_are_unique(self):
        nodes = [_make_node(i, "some text here" * 5, "ch001") for i in range(20)]
        chunks = self.manager.create_chunks(nodes)
        ids = [c.chunk_id for c in chunks]
        assert len(ids) == len(set(ids))

    def test_all_nodes_appear_in_chunks(self):
        nodes = [_make_node(i, f"paragraph {i}" * 10) for i in range(10)]
        chunks = self.manager.create_chunks(nodes)
        all_node_ids = {n.node_id for c in chunks for n in c.nodes}
        expected_ids = {n.node_id for n in nodes}
        assert all_node_ids == expected_ids

    def test_oversized_node_gets_own_chunk(self):
        """A single node larger than max_tokens must get its own chunk."""
        big_text = "word " * 1000  # way over 50 tokens
        nodes = [_make_node(1, big_text)]
        chunks = self.manager.create_chunks(nodes)
        assert len(chunks) == 1
        assert chunks[0].nodes[0].node_id == 1

    def test_merge_small_sections(self):
        """Two small chunks from same chapter should merge."""
        manager = ChunkManager(book_id="book", min_tokens=100, max_tokens=200)
        nodes_a = [_make_node(1, "short", "ch001")]
        nodes_b = [_make_node(2, "also short", "ch001")]
        chunk_a = manager._make_chunk("ch001", nodes_a, 5)
        chunk_b = manager._make_chunk("ch001", nodes_b, 5)
        merged = manager.merge_small_sections([chunk_a, chunk_b])
        assert len(merged) == 1
        assert len(merged[0].nodes) == 2

    def test_chunk_status_default_pending(self):
        nodes = [_make_node(1, "text")]
        chunks = self.manager.create_chunks(nodes)
        assert chunks[0].status == TranslationStatus.PENDING

    def test_combined_text_has_node_ids(self):
        nodes = [_make_node(1, "Hello"), _make_node(2, "World")]
        chunks = self.manager.create_chunks(nodes)
        combined = chunks[0].combined_text
        assert "[1]" in combined
        assert "[2]" in combined
