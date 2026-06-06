"""
src/storage/database.py
Phase 7 — Persistence & Resume

SQLAlchemy ORM for persisting translation progress.
Enables resuming an interrupted translation from the last checkpoint.
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from sqlalchemy import create_engine, Column, String, Integer, Text, DateTime
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.sql import func

from src.models.schemas import Chunk, TranslationRecord, TranslationStatus

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ORM Models
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    pass


class TranslationRecordORM(Base):
    __tablename__ = "translation_records"

    record_id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    book_id = Column(String, nullable=False, index=True)
    chapter_id = Column(String, nullable=False, index=True)
    chunk_id = Column(String, nullable=False, unique=True, index=True)
    status = Column(String, default=TranslationStatus.PENDING.value)
    original_text = Column(Text, default="")
    translated_text = Column(Text, default="")
    error_message = Column(Text, default="")
    attempts = Column(Integer, default=0)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class BookProgressORM(Base):
    __tablename__ = "book_progress"

    book_id = Column(String, primary_key=True)
    source_path = Column(String, nullable=False)
    target_language = Column(String, nullable=False)
    total_chunks = Column(Integer, default=0)
    completed_chunks = Column(Integer, default=0)
    status = Column(String, default="in_progress")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


# ---------------------------------------------------------------------------
# Database Manager
# ---------------------------------------------------------------------------


class TranslationDatabase:
    """
    Manages the SQLite database for translation persistence.

    Usage::

        db = TranslationDatabase("temp/translation.db")
        db.save_chunk_result(chunk)
        pending = db.get_pending_chunks(book_id="abc")
        db.resume_book(book_id="abc")  # -> list of unfinished chunk_ids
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
        logger.debug("TranslationDatabase initialized: %s", db_path)

    # ------------------------------------------------------------------
    # Book progress
    # ------------------------------------------------------------------

    def init_book(
        self,
        book_id: str,
        source_path: str,
        target_language: str,
        total_chunks: int,
    ) -> None:
        """Register a book for translation (idempotent)."""
        with self._Session() as session:
            existing = session.get(BookProgressORM, book_id)
            if existing:
                logger.info("Book '%s' already registered, resuming.", book_id)
                return
            session.add(
                BookProgressORM(
                    book_id=book_id,
                    source_path=source_path,
                    target_language=target_language,
                    total_chunks=total_chunks,
                    status="in_progress",
                )
            )
            session.commit()

    def update_book_progress(self, book_id: str, completed: int) -> None:
        with self._Session() as session:
            book = session.get(BookProgressORM, book_id)
            if book:
                book.completed_chunks = completed
                session.commit()

    def mark_book_done(self, book_id: str) -> None:
        with self._Session() as session:
            book = session.get(BookProgressORM, book_id)
            if book:
                book.status = "done"
                session.commit()

    def get_book_progress(self, book_id: str) -> BookProgressORM | None:
        with self._Session() as session:
            return session.get(BookProgressORM, book_id)

    # ------------------------------------------------------------------
    # Chunk records
    # ------------------------------------------------------------------

    def register_chunk(self, chunk: Chunk, original_text: str) -> None:
        """
        Register a chunk in the database with PENDING status.
        Skips if the chunk_id already exists (idempotent).
        """
        with self._Session() as session:
            existing = (
                session.query(TranslationRecordORM)
                .filter_by(chunk_id=chunk.chunk_id)
                .first()
            )
            if existing:
                return
            session.add(
                TranslationRecordORM(
                    record_id=str(uuid.uuid4()),
                    book_id=chunk.book_id,
                    chapter_id=chunk.chapter_id,
                    chunk_id=chunk.chunk_id,
                    status=TranslationStatus.PENDING.value,
                    original_text=original_text,
                )
            )
            session.commit()

    def save_chunk_result(self, chunk: Chunk) -> None:
        """Persist the result of a translated (or failed) chunk."""
        translated = "\n\n".join(
            f"[{n.node_id}] {n.translated_text or ''}" for n in chunk.nodes
        )
        with self._Session() as session:
            record = (
                session.query(TranslationRecordORM)
                .filter_by(chunk_id=chunk.chunk_id)
                .first()
            )
            if record:
                record.status = chunk.status.value
                record.translated_text = translated
                record.attempts = (record.attempts or 0) + 1
            else:
                session.add(
                    TranslationRecordORM(
                        record_id=str(uuid.uuid4()),
                        book_id=chunk.book_id,
                        chapter_id=chunk.chapter_id,
                        chunk_id=chunk.chunk_id,
                        status=chunk.status.value,
                        translated_text=translated,
                        attempts=1,
                    )
                )
            session.commit()

    def get_completed_chunk_ids(self, book_id: str) -> set[str]:
        """Return chunk_ids that have status=done for the given book."""
        with self._Session() as session:
            rows = (
                session.query(TranslationRecordORM.chunk_id)
                .filter_by(book_id=book_id, status=TranslationStatus.DONE.value)
                .all()
            )
        return {r[0] for r in rows}

    def get_failed_chunks(self, book_id: str) -> list[TranslationRecord]:
        """Return all failed chunks for retry."""
        with self._Session() as session:
            rows = (
                session.query(TranslationRecordORM)
                .filter_by(book_id=book_id, status=TranslationStatus.FAILED.value)
                .all()
            )
        return [
            TranslationRecord(
                record_id=r.record_id,
                book_id=r.book_id,
                chapter_id=r.chapter_id,
                chunk_id=r.chunk_id,
                status=TranslationStatus(r.status),
                original_text=r.original_text or "",
                translated_text=r.translated_text or "",
                error_message=r.error_message or "",
                attempts=r.attempts or 0,
            )
            for r in rows
        ]

    def get_progress_summary(self, book_id: str) -> dict:
        """Return a dict with total/done/failed counts."""
        with self._Session() as session:
            total = (
                session.query(TranslationRecordORM)
                .filter_by(book_id=book_id)
                .count()
            )
            done = (
                session.query(TranslationRecordORM)
                .filter_by(book_id=book_id, status=TranslationStatus.DONE.value)
                .count()
            )
            failed = (
                session.query(TranslationRecordORM)
                .filter_by(book_id=book_id, status=TranslationStatus.FAILED.value)
                .count()
            )
        return {"total": total, "done": done, "failed": failed, "pending": total - done - failed}
