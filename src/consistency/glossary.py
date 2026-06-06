"""
src/consistency/glossary.py
Phase 5 — Translation Consistency Layer

SQLite-backed glossary manager that ensures consistent translation of
character names, places, and terminology across the entire book.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from sqlalchemy import create_engine, text, Column, String, Integer
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.models.schemas import GlossaryEntry

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ORM Model
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    pass


class GlossaryORM(Base):
    __tablename__ = "glossary"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_term = Column(String, nullable=False, index=True)
    target_term = Column(String, nullable=False)
    category = Column(String, default="general")
    book_id = Column(String, nullable=True)  # NULL = global


# ---------------------------------------------------------------------------
# Manager
# ---------------------------------------------------------------------------


class GlossaryManager:
    """
    Manages a SQLite glossary for translation consistency.

    Usage::

        gm = GlossaryManager("temp/translation.db")
        gm.add_entry(GlossaryEntry(source_term="John", target_term="John"))
        glossary = gm.get_glossary_for_prompt()  # dict[str, str]
        text = gm.apply_glossary(translated_text, book_id="abc")
    """

    def __init__(self, db_path: str | Path) -> None:
        db_path = Path(db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)

        self._engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self._engine)
        self._Session = sessionmaker(bind=self._engine)
        logger.debug("GlossaryManager initialized: %s", db_path)

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def add_entry(self, entry: GlossaryEntry) -> None:
        """Insert or update a glossary entry."""
        with self._Session() as session:
            existing = (
                session.query(GlossaryORM)
                .filter_by(source_term=entry.source_term, book_id=entry.book_id)
                .first()
            )
            if existing:
                existing.target_term = entry.target_term
                existing.category = entry.category
            else:
                session.add(
                    GlossaryORM(
                        source_term=entry.source_term,
                        target_term=entry.target_term,
                        category=entry.category,
                        book_id=entry.book_id,
                    )
                )
            session.commit()

    def add_entries(self, entries: list[GlossaryEntry]) -> None:
        """Bulk insert/update entries."""
        for entry in entries:
            self.add_entry(entry)

    def remove_entry(self, source_term: str, book_id: str | None = None) -> None:
        with self._Session() as session:
            session.query(GlossaryORM).filter_by(
                source_term=source_term, book_id=book_id
            ).delete()
            session.commit()

    def load_glossary(
        self, book_id: str | None = None
    ) -> list[GlossaryEntry]:
        """
        Load all entries relevant to a book.
        Returns global entries + book-specific entries.
        """
        with self._Session() as session:
            query = session.query(GlossaryORM).filter(
                (GlossaryORM.book_id == None)  # noqa: E711
                | (GlossaryORM.book_id == book_id)
            )
            rows = query.all()
        return [
            GlossaryEntry(
                source_term=r.source_term,
                target_term=r.target_term,
                category=r.category,
                book_id=r.book_id,
            )
            for r in rows
        ]

    def update_glossary(self, entry: GlossaryEntry) -> None:
        """Alias for add_entry (upsert semantics)."""
        self.add_entry(entry)

    # ------------------------------------------------------------------
    # Application helpers
    # ------------------------------------------------------------------

    def get_glossary_for_prompt(
        self, book_id: str | None = None
    ) -> dict[str, str]:
        """
        Return a simple source→target dict for injection into LLM prompts.
        """
        entries = self.load_glossary(book_id=book_id)
        return {e.source_term: e.target_term for e in entries}

    def apply_glossary(
        self, text: str, book_id: str | None = None
    ) -> str:
        """
        Post-process translated text by enforcing glossary terms.

        Replaces any occurrence of a target_term variant with the
        canonical target_term (useful for correcting model drift).
        """
        entries = self.load_glossary(book_id=book_id)
        for entry in entries:
            if not entry.target_term:
                continue
            # Simple whole-word replacement (case-sensitive)
            pattern = re.compile(
                r"\b" + re.escape(entry.source_term) + r"\b"
            )
            text = pattern.sub(entry.target_term, text)
        return text

    def list_all(self) -> list[GlossaryEntry]:
        """Return every entry in the database."""
        return self.load_glossary(book_id=None)
