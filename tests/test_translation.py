"""
tests/test_translation.py
Unit tests for the Translation Engine (Phase 4).
Uses mock Ollama responses — no actual LLM needed.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.schemas import Chunk, TextNode, TranslationStatus
from src.translation.engine import OllamaClient, TranslationEngine
from src.translation.prompts import build_system_prompt, build_user_prompt


def _make_chunk(nodes_data: list[tuple[int, str]]) -> Chunk:
    nodes = [TextNode(node_id=nid, chapter_id="ch001", text=text) for nid, text in nodes_data]
    return Chunk(
        chunk_id="test-chunk-001",
        chapter_id="ch001",
        book_id="book001",
        nodes=nodes,
        estimated_tokens=100,
    )


class TestPrompts:
    def test_system_prompt_contains_language(self):
        prompt = build_system_prompt("Turkish")
        assert "Turkish" in prompt

    def test_user_prompt_contains_text(self):
        prompt = build_user_prompt("Hello world", "Turkish")
        assert "Hello world" in prompt

    def test_user_prompt_contains_language(self):
        prompt = build_user_prompt("Test", "German")
        assert "German" in prompt

    def test_glossary_injected_in_prompt(self):
        glossary = {"John": "John", "Magic Tower": "Sihir Kulesi"}
        prompt = build_user_prompt("John went to Magic Tower", "Turkish", glossary=glossary)
        assert "Magic Tower" in prompt
        assert "Sihir Kulesi" in prompt


class TestOllamaClient:
    @pytest.mark.asyncio
    async def test_health_check_success(self):
        client = OllamaClient()
        with patch("httpx.AsyncClient") as mock_cls:
            mock_instance = AsyncMock()
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_instance.get.return_value = MagicMock(status_code=200)
            result = await client.health_check()
            assert result is True

    @pytest.mark.asyncio
    async def test_health_check_failure(self):
        client = OllamaClient(base_url="http://127.0.0.1:9999")
        result = await client.health_check()
        assert result is False

    @pytest.mark.asyncio
    async def test_check_model_exists_success(self):
        client = OllamaClient(model="qwen3:8b")
        with patch("httpx.AsyncClient") as mock_cls:
            mock_instance = AsyncMock()
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_response = MagicMock(status_code=200)
            mock_response.json.return_value = {
                "models": [
                    {"name": "llama3.2:3b", "model": "llama3.2:3b"},
                    {"name": "qwen3:8b", "model": "qwen3:8b"},
                ]
            }
            mock_instance.get.return_value = mock_response
            result = await client.check_model_exists()
            assert result is True

    @pytest.mark.asyncio
    async def test_check_model_exists_latest_fallback(self):
        client = OllamaClient(model="qwen3")
        with patch("httpx.AsyncClient") as mock_cls:
            mock_instance = AsyncMock()
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_response = MagicMock(status_code=200)
            mock_response.json.return_value = {
                "models": [
                    {"name": "qwen3:latest", "model": "qwen3:latest"},
                ]
            }
            mock_instance.get.return_value = mock_response
            result = await client.check_model_exists()
            assert result is True

    @pytest.mark.asyncio
    async def test_check_model_exists_not_found(self):
        client = OllamaClient(model="qwen3.2:3b")
        with patch("httpx.AsyncClient") as mock_cls:
            mock_instance = AsyncMock()
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_response = MagicMock(status_code=200)
            mock_response.json.return_value = {
                "models": [
                    {"name": "llama3.2:3b", "model": "llama3.2:3b"},
                    {"name": "qwen3:8b", "model": "qwen3:8b"},
                ]
            }
            mock_instance.get.return_value = mock_response
            result = await client.check_model_exists()
            assert result is False

    @pytest.mark.asyncio
    async def test_get_available_models(self):
        client = OllamaClient()
        with patch("httpx.AsyncClient") as mock_cls:
            mock_instance = AsyncMock()
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_response = MagicMock(status_code=200)
            mock_response.json.return_value = {
                "models": [
                    {"name": "llama3.2:3b"},
                    {"name": "qwen3:8b"},
                ]
            }
            mock_instance.get.return_value = mock_response
            result = await client.get_available_models()
            assert result == ["llama3.2:3b", "qwen3:8b"]


class TestTranslationEngine:
    def _make_engine_with_mock(self, response: str) -> TranslationEngine:
        mock_client = AsyncMock(spec=OllamaClient)
        mock_client.generate.return_value = response
        return TranslationEngine(
            target_language="Turkish",
            ollama_client=mock_client,
        )

    @pytest.mark.asyncio
    async def test_translate_chunk_done_status(self):
        engine = self._make_engine_with_mock("[1] Merhaba dünya")
        chunk = _make_chunk([(1, "Hello world")])
        result = await engine.translate_chunk(chunk)
        assert result.status == TranslationStatus.DONE

    @pytest.mark.asyncio
    async def test_translate_chunk_assigns_translation(self):
        engine = self._make_engine_with_mock("[1] Merhaba")
        chunk = _make_chunk([(1, "Hello")])
        result = await engine.translate_chunk(chunk)
        assert result.nodes[0].translated_text == "Merhaba"

    @pytest.mark.asyncio
    async def test_translate_chunk_multi_node(self):
        response = "[1] Birinci\n\n[2] İkinci"
        engine = self._make_engine_with_mock(response)
        chunk = _make_chunk([(1, "First"), (2, "Second")])
        result = await engine.translate_chunk(chunk)
        assert result.nodes[0].translated_text == "Birinci"
        assert result.nodes[1].translated_text == "İkinci"

    @pytest.mark.asyncio
    async def test_translate_chunk_retry_on_failure(self):
        mock_client = AsyncMock(spec=OllamaClient)
        mock_client.generate.side_effect = [
            Exception("Connection error"),
            "[1] Merhaba",
        ]
        engine = TranslationEngine(
            target_language="Turkish",
            ollama_client=mock_client,
            retry_delay=0.01,  # fast for tests
        )
        chunk = _make_chunk([(1, "Hello")])
        result = await engine.translate_chunk(chunk)
        assert result.status == TranslationStatus.DONE
        assert mock_client.generate.call_count == 2

    @pytest.mark.asyncio
    async def test_translate_chunk_fails_after_max_retries(self):
        mock_client = AsyncMock(spec=OllamaClient)
        mock_client.generate.side_effect = Exception("Always fails")
        engine = TranslationEngine(
            target_language="Turkish",
            ollama_client=mock_client,
            max_retries=2,
            retry_delay=0.01,
        )
        chunk = _make_chunk([(1, "Hello")])
        result = await engine.translate_chunk(chunk)
        assert result.status == TranslationStatus.FAILED

    @pytest.mark.asyncio
    async def test_parallel_translation(self):
        mock_client = AsyncMock(spec=OllamaClient)
        mock_client.generate.return_value = "[1] Çeviri"
        engine = TranslationEngine(
            target_language="Turkish",
            ollama_client=mock_client,
            workers=2,
        )
        chunks = [_make_chunk([(i, f"Text {i}")]) for i in range(5)]
        for i, c in enumerate(chunks):
            c.chunk_id = f"chunk-{i}"
        results = await engine.translate_chunks_parallel(chunks)
        assert len(results) == 5
        assert all(r.status == TranslationStatus.DONE for r in results)
