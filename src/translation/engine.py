"""
src/translation/engine.py
Phase 4 & 8 — Translation Engine + Parallel Processing

Async Ollama integration with retry logic and a worker pool for
3–5 concurrent translation requests.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import AsyncIterator

import httpx

from src.models.schemas import Chunk, TextNode, TranslationStatus
from src.translation.prompts import build_system_prompt, build_user_prompt

logger = logging.getLogger(__name__)

# Separator used inside the LLM prompt/response to identify node IDs
_NODE_PATTERN = re.compile(r"^\[(\d+)\]\s*(.*)", re.MULTILINE)


class OllamaClient:
    """
    Thin async wrapper around the Ollama /api/chat endpoint.
    Uses httpx with a long timeout for large model responses.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen3:8b",
        timeout: float = 300.0,
        temperature: float = 0.3,
        top_p: float = 0.9,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self.top_p = top_p

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """
        Send a chat request to Ollama and return the full response text.
        Uses /api/chat with non-streaming mode for simplicity.
        """
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "top_p": self.top_p,
            },
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/api/chat",
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        # Ollama chat response shape: {"message": {"content": "..."}}
        return data["message"]["content"].strip()

    async def health_check(self) -> bool:
        """Return True if Ollama is reachable."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                return r.status_code == 200
        except Exception:
            return False

    async def check_model_exists(self) -> bool:
        """Return True if the configured model exists in Ollama's local tags."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                if r.status_code != 200:
                    return False
                data = r.json()
                models = data.get("models", [])
                
                # Collect both 'name' and 'model' attributes from the tags response
                model_names = set()
                for m in models:
                    if "name" in m:
                        model_names.add(m["name"])
                    if "model" in m:
                        model_names.add(m["model"])
                
                # Check exact match
                if self.model in model_names:
                    return True
                
                # Check with ':latest' suffix if no tag is specified in the model name
                if ":" not in self.model:
                    if f"{self.model}:latest" in model_names:
                        return True
                    
                return False
        except Exception:
            return False

    async def get_available_models(self) -> list[str]:
        """Fetch list of available models from Ollama."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                if r.status_code == 200:
                    data = r.json()
                    return [m.get("name") for m in data.get("models", []) if m.get("name")]
        except Exception:
            pass
        return []


class TranslationEngine:
    """
    Translates Chunks using an OllamaClient.

    Supports:
    - Single-chunk async translation
    - Retry on failure
    - Parallel worker pool (Phase 8)

    Usage::

        engine = TranslationEngine(target_language="Turkish")
        await engine.translate_chunk(chunk)
        # chunk.nodes now have translated_text filled in
    """

    def __init__(
        self,
        target_language: str = "Turkish",
        target_lang_code: str = "tr",
        ollama_client: OllamaClient | None = None,
        max_retries: int = 3,
        retry_delay: float = 5.0,
        workers: int = 3,
        glossary: dict[str, str] | None = None,
    ) -> None:
        self.target_language = target_language
        self.target_lang_code = target_lang_code
        self.client = ollama_client or OllamaClient()
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.workers = workers
        self.glossary = glossary or {}

        self._system_prompt = build_system_prompt(target_language)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def translate_chunk(self, chunk: Chunk) -> Chunk:
        """
        Translate all nodes in a chunk in a single LLM call.

        The combined text uses [node_id] prefixes so the model can
        return translations aligned to the original nodes.
        """
        chunk.status = TranslationStatus.IN_PROGRESS
        prompt_text = chunk.combined_text  # "[1] text\n\n[2] text ..."

        user_prompt = build_user_prompt(
            text=prompt_text,
            target_language=self.target_language,
            glossary=self.glossary if self.glossary else None,
        )

        for attempt in range(1, self.max_retries + 1):
            try:
                raw_response = await self.client.generate(
                    system_prompt=self._system_prompt,
                    user_prompt=user_prompt,
                )
                self._parse_response(chunk, raw_response)
                chunk.status = TranslationStatus.DONE
                logger.debug(
                    "Chunk '%s' translated (%d node(s))",
                    chunk.chunk_id[:8],
                    len(chunk.nodes),
                )
                return chunk
            except Exception as exc:
                logger.warning(
                    "Chunk '%s' attempt %d/%d failed: %s",
                    chunk.chunk_id[:8],
                    attempt,
                    self.max_retries,
                    exc,
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * attempt)

        chunk.status = TranslationStatus.FAILED
        logger.error("Chunk '%s' failed after %d attempts", chunk.chunk_id[:8], self.max_retries)
        return chunk

    async def retry_failed_translation(self, chunk: Chunk) -> Chunk:
        """Reset status and retry a previously failed chunk."""
        chunk.status = TranslationStatus.PENDING
        return await self.translate_chunk(chunk)

    async def translate_chunks_parallel(
        self,
        chunks: list[Chunk],
        progress_callback: "Callable[[Chunk], None] | None" = None,
    ) -> list[Chunk]:
        """
        Translate a list of chunks using a bounded async worker pool.

        Args:
            chunks: All chunks to translate.
            progress_callback: Optional callback called after each chunk completes.

        Returns:
            The same list of chunks with translations filled in.
        """
        semaphore = asyncio.Semaphore(self.workers)

        async def _translate_with_sem(chunk: Chunk) -> Chunk:
            async with semaphore:
                result = await self.translate_chunk(chunk)
                if progress_callback:
                    progress_callback(result)
                return result

        results = await asyncio.gather(
            *(_translate_with_sem(c) for c in chunks),
            return_exceptions=False,
        )
        return list(results)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _parse_response(self, chunk: Chunk, response: str) -> None:
        """
        Parse the model response and assign translated_text to each node.

        Expected format (mirrors the prompt):
            [1] Translated text for node 1
            [2] Translated text for node 2

        Uses a greedy multi-line capture: text between [N] and the next [M]
        marker (or end of response) is treated as node N's translation.
        Falls back to sequential assignment if parsing fails.
        """
        id_to_node: dict[int, TextNode] = {n.node_id: n for n in chunk.nodes}

        # Split response into segments by [N] markers, capturing multi-line text
        # Pattern: find [N] then capture everything until next [M] or end
        segments = re.split(r"(?m)^\[(\d+)\][ \t]*", response)
        # segments[0] = text before first marker (preamble, discard)
        # segments[1], segments[2] = ("1", "translated text"), ...
        parsed_any = False
        if len(segments) > 1:
            # Pairs: (node_id_str, translated_text)
            pairs = list(zip(segments[1::2], segments[2::2]))
            for node_id_str, translated in pairs:
                try:
                    node_id = int(node_id_str)
                except ValueError:
                    continue
                if node_id in id_to_node:
                    id_to_node[node_id].translated_text = translated.strip()
                    parsed_any = True

        if parsed_any:
            # Check for missing nodes
            missing = [n for n in chunk.nodes if not n.translated_text]
            if missing:
                logger.warning(
                    "Chunk '%s': %d node(s) missing translation after parse; "
                    "using original text as fallback.",
                    chunk.chunk_id[:8],
                    len(missing),
                )
                for node in missing:
                    node.translated_text = node.text
        else:
            # No [N] markers found at all — try sequential assignment
            logger.warning(
                "Chunk '%s': no [N] markers found in response, using sequential fallback.",
                chunk.chunk_id[:8],
            )
            self._sequential_fallback(chunk, response)

    @staticmethod
    def _sequential_fallback(chunk: Chunk, response: str) -> None:
        """
        When marker-based parsing fails entirely, split the response by
        newlines (single or double) and assign sequentially to nodes.
        """
        # Try double-newline split first, then single-line
        parts = [p.strip() for p in response.split("\n\n") if p.strip()]
        if len(parts) < len(chunk.nodes):
            parts = [p.strip() for p in response.split("\n") if p.strip()]

        for i, node in enumerate(chunk.nodes):
            if i < len(parts):
                node.translated_text = parts[i]
            else:
                # Leave original text as placeholder if we ran out of parts
                node.translated_text = node.text
