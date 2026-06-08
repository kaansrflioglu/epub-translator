"""
src/translation/prompts.py
Phase 4 — Prompt Templates

Defines the system and user prompts sent to the Ollama model.
"""

from __future__ import annotations

SYSTEM_PROMPT = """\
You are an expert literary translator. Translate the given text into {target_language}.

CRITICAL RULES — follow every single one without exception:
1. Translate ALL text. Do NOT skip any lines or segments.
2. Every line that starts with [N] (a number in brackets) MUST appear in your output with the same [N] prefix.
3. Preserve the exact [N] prefix numbers — do not change, merge, or drop them.
4. Output ONLY the translated lines. No explanations, notes, or extra commentary.
5. Preserve the original tone, style, and literary voice faithfully.
6. Proper nouns, names, and places in the glossary must use the exact specified translation.
7. Keep the same number of output lines as input lines with [N] prefixes.
"""

USER_PROMPT_TEMPLATE = """\
Translate the following text to {target_language}.{glossary_section}

Each line begins with [N] where N is a number. You MUST output every [N] line translated.

INPUT:
{text}

OUTPUT (translated, keeping every [N] prefix):
"""

GLOSSARY_HINT_TEMPLATE = """

Terminology to use consistently:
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
    glossary_section = ""
    if glossary:
        entries = "\n".join(
            f"  {src} → {tgt}" for src, tgt in glossary.items()
        )
        glossary_section = GLOSSARY_HINT_TEMPLATE.format(entries=entries)

    return USER_PROMPT_TEMPLATE.format(
        target_language=target_language,
        glossary_section=glossary_section,
        text=text,
    ).strip()
