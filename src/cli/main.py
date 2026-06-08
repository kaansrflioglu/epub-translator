"""
src/cli/main.py
Phase 10 — CLI Interface

Typer-based command-line interface for the EPUB Translator.

Commands:
    translate-book  Translate an EPUB file.
    resume          Resume an interrupted translation.
    glossary        Manage the glossary database.
    status          Show translation progress.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

from src.chunking.chunker import ChunkManager
from src.consistency.glossary import GlossaryManager
from src.epub_builder.builder import EpubBuilder
from src.epub_parser.parser import EpubParser
from src.extractor.extractor import ContentExtractor
from src.models.schemas import Chunk, GlossaryEntry, TranslationStatus
from src.storage.database import TranslationDatabase
from src.translation.engine import OllamaClient, TranslationEngine

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = typer.Typer(
    name="translate-book",
    help="🌐 Local AI EPUB Translator — powered by Ollama (Qwen3 8B)",
    rich_markup_mode="rich",
    add_completion=False,
)
glossary_app = typer.Typer(help="Manage the translation glossary.")
app.add_typer(glossary_app, name="glossary")

console = Console()

_LANG_MAP = {
    "tr": "Turkish",
    "en": "English",
    "de": "German",
    "es": "Spanish",
    "fr": "French",
    "it": "Italian",
    "ru": "Russian",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "pt": "Portuguese",
    "nl": "Dutch",
    "pl": "Polish",
    "ar": "Arabic",
    "hi": "Hindi",
}


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )


def _load_config(config_path: str | None) -> dict:
    default = Path(__file__).parent.parent.parent / "config" / "default.yaml"
    path = Path(config_path) if config_path else default
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


# ---------------------------------------------------------------------------
# Main translate command
# ---------------------------------------------------------------------------


@app.command()
def translate(
    epub_path: Path = typer.Argument(..., help="Path to the EPUB file to translate."),
    target: Optional[str] = typer.Option(None, "--target", "-t", help="Target language code (e.g. tr, de, es)."),
    target_language: Optional[str] = typer.Option(None, "--language", "-l", help="Target language name in English."),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="Ollama model name."),
    workers: Optional[int] = typer.Option(None, "--workers", "-w", help="Number of parallel translation workers."),
    chunk_max_tokens: Optional[int] = typer.Option(None, "--chunk-max-tokens", help="Max tokens per translation chunk (lower = better for small models, e.g. 500)."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output directory (default: output/)."),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite database path for progress."),
    config: Optional[str] = typer.Option(None, "--config", "-c", help="Path to config YAML."),
    resume: bool = typer.Option(False, "--resume", "-r", help="Resume a previous interrupted translation."),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose/debug logging."),
) -> None:
    """
    [bold green]Translate[/bold green] an EPUB file using a local Ollama model.

    [dim]Example:[/dim]
        translate-book my_book.epub --target tr --model qwen3:8b
    """
    _setup_logging(verbose)
    cfg = _load_config(config)

    # Resolve paths
    if not epub_path.exists():
        console.print(f"[red]Error:[/red] File not found: {epub_path}")
        raise typer.Exit(1)

    output_dir = output or Path(cfg.get("storage", {}).get("output_dir", "output"))
    db_path = db or Path(cfg.get("storage", {}).get("db_path", "temp/translation.db"))

    # Resolve settings (CLI option -> Config file -> Default fallback)
    translation_cfg = cfg.get("translation", {})
    resolved_target = target or translation_cfg.get("target_lang_code") or "en"
    if target_language is not None:
        resolved_target_lang = target_language
    elif target is not None:
        resolved_target_lang = _LANG_MAP.get(target.lower(), "English")
    else:
        config_lang = translation_cfg.get("target_language")
        if config_lang:
            resolved_target_lang = config_lang
        else:
            resolved_target_lang = _LANG_MAP.get(resolved_target.lower(), "English")

    ollama_cfg = cfg.get("ollama", {})
    resolved_model = model or ollama_cfg.get("model") or "qwen3:8b"
    resolved_workers = workers or translation_cfg.get("workers") or 3
    base_url = ollama_cfg.get("base_url", "http://localhost:11434")
    timeout = float(ollama_cfg.get("timeout", 300))

    console.print(
        Panel.fit(
            f"[bold cyan]📚 EPUB Translator[/bold cyan]\n"
            f"[dim]File:[/dim] {epub_path.name}\n"
            f"[dim]Model:[/dim] {resolved_model}\n"
            f"[dim]Target:[/dim] {resolved_target_lang} ({resolved_target})\n"
            f"[dim]Workers:[/dim] {resolved_workers}",
            border_style="cyan",
        )
    )

    asyncio.run(
        _run_translation(
            epub_path=epub_path,
            target_language=resolved_target_lang,
            target_lang_code=resolved_target,
            model=resolved_model,
            workers=resolved_workers,
            chunk_max_tokens=chunk_max_tokens or translation_cfg.get("chunk_max_tokens") or 3000,
            output_dir=output_dir,
            db_path=db_path,
            base_url=base_url,
            timeout=timeout,
            resume=resume,
        )
    )


async def _run_translation(
    epub_path: Path,
    target_language: str,
    target_lang_code: str,
    model: str,
    workers: int,
    chunk_max_tokens: int,
    output_dir: Path,
    db_path: Path,
    base_url: str,
    timeout: float,
    resume: bool,
) -> None:
    """Core async translation pipeline."""

    # --- Step 1: Health check ---
    client = OllamaClient(
        base_url=base_url,
        model=model,
        timeout=timeout,
    )
    console.print("[dim]Checking Ollama connection...[/dim]")
    if not await client.health_check():
        console.print(
            f"[red]Cannot connect to Ollama at {base_url}.[/red]\n"
            "[yellow]Make sure Ollama is running: [bold]ollama serve[/bold][/yellow]"
        )
        raise typer.Exit(1)

    # Check if the specific model exists
    if not await client.check_model_exists():
        available = await client.get_available_models()
        available_str = ", ".join(f"[bold cyan]{m}[/bold cyan]" for m in available) if available else "None found"
        console.print(
            f"[red]Error: Model '{model}' not found in Ollama.[/red]\n"
            f"[yellow]Available models: {available_str}[/yellow]\n"
            f"[dim]To install this model, run: ollama pull {model}[/dim]"
        )
        raise typer.Exit(1)

    console.print(f"[green]✓[/green] Ollama connected — model: [bold]{model}[/bold]")

    # --- Step 2: Parse EPUB ---
    console.print("\n[bold]Step 1/6:[/bold] Parsing EPUB...")
    parser = EpubParser(epub_path)
    book = parser.parse()
    console.print(
        f"[green]✓[/green] '{book.metadata.title or epub_path.stem}' "
        f"— {len(book.chapters)} chapter(s)"
    )

    # --- Step 3: Extract text nodes ---
    console.print("\n[bold]Step 2/6:[/bold] Extracting text nodes...")
    extractor = ContentExtractor()
    all_nodes = []
    for chapter in book.chapters:
        nodes = extractor.extract(chapter)
        all_nodes.extend(nodes)
    console.print(f"[green]✓[/green] {len(all_nodes)} text node(s) extracted")

    # --- Step 4: Create chunks ---
    console.print("\n[bold]Step 3/6:[/bold] Creating translation chunks...")
    chunk_min_tokens = max(100, chunk_max_tokens // 3)
    chunker = ChunkManager(
        book_id=book.book_id,
        min_tokens=chunk_min_tokens,
        max_tokens=chunk_max_tokens,
    )
    chunks = chunker.create_chunks(all_nodes)
    chunks = chunker.merge_small_sections(chunks)
    console.print(f"[green]✓[/green] {len(chunks)} chunk(s) created (max {chunk_max_tokens} tokens each)")

    # --- Step 5: Database / Resume ---
    db = TranslationDatabase(db_path)
    db.init_book(
        book_id=book.book_id,
        source_path=str(epub_path),
        target_language=target_language,
        total_chunks=len(chunks),
    )

    # Load glossary
    gm = GlossaryManager(db_path)
    glossary = gm.get_glossary_for_prompt(book_id=book.book_id)

    # Filter already-done chunks when resuming
    if resume:
        done_ids = db.get_completed_chunk_ids(book.book_id)
        pending_chunks = [c for c in chunks if c.chunk_id not in done_ids]
        console.print(
            f"[yellow]Resuming:[/yellow] {len(pending_chunks)} chunk(s) remaining "
            f"({len(done_ids)} already done)"
        )
    else:
        pending_chunks = chunks

    if not pending_chunks:
        console.print("[green]✓ All chunks already translated! Building EPUB...[/green]")
    else:
        # Register pending chunks
        for chunk in pending_chunks:
            db.register_chunk(chunk, chunk.combined_text)

        # --- Step 6: Translate ---
        console.print(f"\n[bold]Step 4/6:[/bold] Translating {len(pending_chunks)} chunk(s)...")
        engine = TranslationEngine(
            target_language=target_language,
            target_lang_code=target_lang_code,
            ollama_client=client,
            workers=workers,
            glossary=glossary,
        )

        completed = [0]

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Translating...", total=len(pending_chunks))

            def _on_chunk_done(chunk: Chunk) -> None:
                db.save_chunk_result(chunk)
                completed[0] += 1
                db.update_book_progress(book.book_id, completed[0])
                status_icon = "[green]✓[/green]" if chunk.status == TranslationStatus.DONE else "[red]✗[/red]"
                progress.advance(task)
                progress.console.print(
                    f"  {status_icon} chunk {chunk.chunk_id[:8]} "
                    f"[dim]({chunk.chapter_id})[/dim]",
                    highlight=False,
                )

            await engine.translate_chunks_parallel(
                pending_chunks, progress_callback=_on_chunk_done
            )

        summary = db.get_progress_summary(book.book_id)
        console.print(
            f"\n[green]✓[/green] Translation complete — "
            f"done: {summary['done']}, failed: {summary['failed']}"
        )

    # --- Step 7: Apply translations back to chapters ---
    console.print("\n[bold]Step 5/6:[/bold] Applying translations...")

    # Build a node_id -> translated_text lookup from all chunks
    node_translations: dict[int, str] = {}
    for chunk in chunks:
        for node in chunk.nodes:
            if node.translated_text:
                node_translations[node.node_id] = node.translated_text

    # Apply per-chapter
    translated_chapters: dict[str, str] = {}
    for chapter in book.chapters:
        nodes = extractor.extract(chapter)
        for node in nodes:
            node.translated_text = node_translations.get(node.node_id, node.text)
        translated_html = extractor.inject(chapter, nodes)
        translated_chapters[chapter.chapter_id] = translated_html

    # --- Step 8: Build EPUB ---
    console.print("\n[bold]Step 6/6:[/bold] Building translated EPUB...")
    builder = EpubBuilder(original_epub_path=epub_path, run_qa=True)
    output_path = builder.build(book, translated_chapters, output_dir=output_dir)

    db.mark_book_done(book.book_id)

    console.print(
        Panel.fit(
            f"[bold green]✅ Translation complete![/bold green]\n\n"
            f"[dim]Output:[/dim] [cyan]{output_path}[/cyan]",
            border_style="green",
        )
    )


# ---------------------------------------------------------------------------
# Status command
# ---------------------------------------------------------------------------


@app.command()
def status(
    epub_path: Path = typer.Argument(..., help="Path to the original EPUB file."),
    db: Optional[Path] = typer.Option(None, "--db", help="Database path."),
) -> None:
    """Show translation progress for a book."""
    _setup_logging(False)
    db_path = db or Path("temp/translation.db")

    parser = EpubParser(epub_path)
    book = parser.parse()

    database = TranslationDatabase(db_path)
    summary = database.get_progress_summary(book.book_id)
    book_progress = database.get_book_progress(book.book_id)

    if not book_progress:
        console.print("[yellow]No translation started for this book.[/yellow]")
        return

    table = Table(title=f"Translation Status: {book.metadata.title or epub_path.stem}")
    table.add_column("Metric", style="dim")
    table.add_column("Value", style="bold")

    table.add_row("Book ID", book.book_id)
    table.add_row("Status", book_progress.status)
    table.add_row("Target Language", book_progress.target_language)
    table.add_row("Total Chunks", str(summary["total"]))
    table.add_row("Done", f"[green]{summary['done']}[/green]")
    table.add_row("Failed", f"[red]{summary['failed']}[/red]")
    table.add_row("Pending", str(summary["pending"]))

    if summary["total"] > 0:
        pct = summary["done"] / summary["total"] * 100
        table.add_row("Progress", f"{pct:.1f}%")

    console.print(table)


# ---------------------------------------------------------------------------
# Glossary subcommands
# ---------------------------------------------------------------------------


@glossary_app.command("add")
def glossary_add(
    source: str = typer.Argument(..., help="Source term (original language)."),
    target: str = typer.Argument(..., help="Target term (translated language)."),
    category: str = typer.Option("general", help="Category: character, place, term, general."),
    db: Optional[Path] = typer.Option(None, "--db", help="Database path."),
) -> None:
    """Add a term to the glossary."""
    db_path = db or Path("temp/translation.db")
    gm = GlossaryManager(db_path)
    gm.add_entry(GlossaryEntry(source_term=source, target_term=target, category=category))
    console.print(f"[green]✓[/green] Added: [bold]{source}[/bold] → [bold]{target}[/bold]")


@glossary_app.command("list")
def glossary_list(
    db: Optional[Path] = typer.Option(None, "--db", help="Database path."),
) -> None:
    """List all glossary entries."""
    db_path = db or Path("temp/translation.db")
    gm = GlossaryManager(db_path)
    entries = gm.list_all()

    if not entries:
        console.print("[yellow]Glossary is empty.[/yellow]")
        return

    table = Table(title="Glossary")
    table.add_column("Source Term")
    table.add_column("Target Term")
    table.add_column("Category")
    table.add_column("Book ID")

    for e in entries:
        table.add_row(e.source_term, e.target_term, e.category, e.book_id or "[global]")

    console.print(table)


@glossary_app.command("remove")
def glossary_remove(
    source: str = typer.Argument(..., help="Source term to remove."),
    db: Optional[Path] = typer.Option(None, "--db", help="Database path."),
) -> None:
    """Remove a term from the glossary."""
    db_path = db or Path("temp/translation.db")
    gm = GlossaryManager(db_path)
    gm.remove_entry(source)
    console.print(f"[green]✓[/green] Removed: [bold]{source}[/bold]")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


if __name__ == "__main__":
    app()
