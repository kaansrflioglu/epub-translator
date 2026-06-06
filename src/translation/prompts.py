"""
src/translation/prompts.py
Phase 4 — Prompt Templates

Defines the system and user prompts sent to the Ollama model.
"""

from __future__ import annotations

SYSTEM_PROMPT = """\
You are a professional literary translator. Your task is to translate the given text \
into {target_language}.

Rules you MUST follow:
1. Preserve the exact meaning, tone, and style of the original.
2. Preserve all formatting markers exactly as they appear (e.g. [1], [2]).
3. Return ONLY the translated text — no explanations, comments, or notes.
4. Never add extra text before or after the translation.
5. If a line starts with [N] (where N is a number), keep that prefix unchanged.
6. Preserve literary tone: do not make it flat or robotic.
7. Names, places, and technical terms in the glossary must be translated exactly \
as specified.
"""

USER_PROMPT_TEMPLATE = """\
Translate the following text to {target_language}:

{glossary_hint}

--- TEXT TO TRANSLATE ---
{text}
--- END TEXT ---
"""

GLOSSARY_HINT_TEMPLATE = """\
Important terminology to use consistently:
{entries}
"""


def build_system_prompt(target_language: str) -> str:
    """Return the system prompt for the given target language."""
    return SYSTEM_PROMPT.format(target_language=target_language)


def build_user_prompt(
    text: str,
    target_language: str,
    glossary: dict[str, str] | None = None,
) -> str:
    """
    Build the user-turn prompt.

    Args:
        text: The text to translate (may contain [N] prefixes for nodes).
        target_language: Human-readable target language name.
        glossary: Optional mapping of source_term -> target_term.

    Returns:
        A formatted prompt string ready to send to the model.
    """
    glossary_hint = ""
    if glossary:
        entries = "\n".join(
            f"  {src} → {tgt}" for src, tgt in glossary.items()
        )
        glossary_hint = GLOSSARY_HINT_TEMPLATE.format(entries=entries)

    return USER_PROMPT_TEMPLATE.format(
        target_language=target_language,
        glossary_hint=glossary_hint,
        text=text,
    ).strip()
