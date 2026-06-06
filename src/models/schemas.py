"""
src/models/schemas.py
Pydantic v2 data models for the EPUB Translator pipeline.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------


class TranslationStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


# ---------------------------------------------------------------------------
# EPUB / Document models
# ---------------------------------------------------------------------------


class EpubMetadata(BaseModel):
    """Metadata extracted from the EPUB file."""

    title: str = ""
    author: str = ""
    language: str = ""
    identifier: str = ""
    publisher: str = ""
    description: str = ""


class Chapter(BaseModel):
    """A single XHTML document (chapter) inside the EPUB."""

    chapter_id: str
    title: str = ""
    file_name: str
    html: str                       # Raw HTML content of the chapter
    order: int = 0                  # Reading order index


class BookDocument(BaseModel):
    """Top-level representation of a parsed EPUB."""

    book_id: str
    source_path: str
    metadata: EpubMetadata
    chapters: list[Chapter] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Extraction models
# ---------------------------------------------------------------------------


class TextNode(BaseModel):
    """A single extractable text node inside an HTML document."""

    node_id: int
    chapter_id: str
    xpath: str = ""                 # CSS path hint for re-injection
    text: str
    translated_text: Optional[str] = None


# ---------------------------------------------------------------------------
# Chunking models
# ---------------------------------------------------------------------------


class Chunk(BaseModel):
    """A group of TextNodes sent together to the translation engine."""

    chunk_id: str
    chapter_id: str
    book_id: str
    nodes: list[TextNode]
    estimated_tokens: int = 0
    status: TranslationStatus = TranslationStatus.PENDING

    @property
    def combined_text(self) -> str:
        """All node texts joined with a separator for the LLM prompt."""
        return "\n\n".join(
            f"[{n.node_id}] {n.text}" for n in self.nodes
        )


# ---------------------------------------------------------------------------
# Translation models
# ---------------------------------------------------------------------------


class TranslationRecord(BaseModel):
    """Persisted record of a translation attempt stored in the database."""

    record_id: str
    book_id: str
    chapter_id: str
    chunk_id: str
    status: TranslationStatus = TranslationStatus.PENDING
    original_text: str = ""
    translated_text: str = ""
    error_message: str = ""
    attempts: int = 0


# ---------------------------------------------------------------------------
# Glossary models
# ---------------------------------------------------------------------------


class GlossaryEntry(BaseModel):
    """A single terminology entry in the glossary."""

    source_term: str
    target_term: str
    category: str = "general"       # e.g. character, place, term
    book_id: Optional[str] = None   # None = global
