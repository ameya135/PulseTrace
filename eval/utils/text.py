from __future__ import annotations

import re
from typing import Any

from pulsetrace_core.models import Span

# Common keys to search for text content in payloads
_INPUT_TEXT_KEYS = (
    "text",
    "content",
    "input",
    "message",
    "prompt",
    "query",
    "question",
    "instruction",
)

_OUTPUT_TEXT_KEYS = (
    "text",
    "content",
    "output",
    "message",
    "result",
    "answer",
    "response",
    "generated_text",
)


def extract_input_text(span: Span) -> str | None:
    """
    Extract input text from a span's input_payload.

    Searches for common keys and falls back to joining all string values.

    Args:
        span: The span to extract text from

    Returns:
        Extracted text string or None if no text found
    """
    payload = span.input_payload
    if payload is None:
        return None

    # First, try to find direct text value
    for key in _INPUT_TEXT_KEYS:
        value = payload.get(key)
        if isinstance(value, str):
            return value.strip()

        # Handle nested structures
        if isinstance(value, dict):
            for subkey in _INPUT_TEXT_KEYS:
                subvalue = value.get(subkey)
                if isinstance(subvalue, str):
                    return subvalue.strip()

        # Handle lists
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    return item.strip()
                if isinstance(item, dict):
                    for subkey in _INPUT_TEXT_KEYS:
                        subvalue = item.get(subkey)
                        if isinstance(subvalue, str):
                            return subvalue.strip()

    # Fallback: join all string values from payload
    parts: list[str] = []

    def extract_strings(obj: Any) -> None:
        """Recursively extract strings from nested structures."""
        if isinstance(obj, str):
            parts.append(obj)
        elif isinstance(obj, dict):
            for v in obj.values():
                extract_strings(v)
        elif isinstance(obj, list):
            for v in obj:
                extract_strings(v)

    extract_strings(payload)

    return " ".join(parts).strip() if parts else None


def extract_output_text(span: Span) -> str | None:
    """
    Extract output text from a span's output_payload.

    Searches for common keys and falls back to joining all string values.

    Args:
        span: The span to extract text from

    Returns:
        Extracted text string or None if no text found
    """
    payload = span.output_payload
    if payload is None:
        return None

    # First, try to find direct text value
    for key in _OUTPUT_TEXT_KEYS:
        value = payload.get(key)
        if isinstance(value, str):
            return value.strip()

        # Handle nested structures
        if isinstance(value, dict):
            for subkey in _OUTPUT_TEXT_KEYS:
                subvalue = value.get(subkey)
                if isinstance(subvalue, str):
                    return subvalue.strip()

        # Handle lists
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    return item.strip()
                if isinstance(item, dict):
                    for subkey in _OUTPUT_TEXT_KEYS:
                        subvalue = item.get(subkey)
                        if isinstance(subvalue, str):
                            return subvalue.strip()

    # Fallback: join all string values from payload
    parts: list[str] = []

    def extract_strings(obj: Any) -> None:
        """Recursively extract strings from nested structures."""
        if isinstance(obj, str):
            parts.append(obj)
        elif isinstance(obj, dict):
            for v in obj.values():
                extract_strings(v)
        elif isinstance(obj, list):
            for v in obj:
                extract_strings(v)

    extract_strings(payload)

    return " ".join(parts).strip() if parts else None


def sanitize_for_prompt(text: str | None, max_length: int = 10_000) -> str:
    """
    Sanitize text for use in LLM prompts to prevent injection.

    Removes:
    - Null bytes and control characters
    - Excessive whitespace
    - Suspicious HTML/script tags
    - Markdown code blocks (from external sources)

    Args:
        text: Text to sanitize
        max_length: Maximum length to allow

    Returns:
        Sanitized text string
    """
    if text is None:
        return ""

    # Remove null bytes and control characters
    sanitized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", text)

    # Remove suspicious patterns
    sanitized = re.sub(r"```json\s*", "", sanitized)
    sanitized = re.sub(r"```python\s*", "", sanitized)
    sanitized = re.sub(r"```", "", sanitized)

    # Remove HTML/script tags (basic)
    sanitized = re.sub(r"<script[^>]*>.*?</script>", "", sanitized, flags=re.IGNORECASE | re.DOTALL)
    sanitized = re.sub(r"<[^>]+>", "", sanitized)

    # Normalize whitespace
    sanitized = re.sub(r"\s+", " ", sanitized)
    sanitized = sanitized.strip()

    # Limit length
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length]

    return sanitized


def truncate_with_ellipsis(text: str, max_length: int = 500) -> str:
    """
    Truncate text to max_length, adding ellipsis if truncated.

    Args:
        text: Text to truncate
        max_length: Maximum length

    Returns:
        Truncated text with ellipsis if needed
    """
    if len(text) <= max_length:
        return text
    return text[: max_length - 3] + "..."


def join_parts(parts: list[Any], separator: str = " ") -> str:
    """
    Join a list of parts, converting to strings and filtering None.

    Args:
        parts: List of parts to join
        separator: String to join with

    Returns:
        Joined string
    """
    return separator.join(str(p) for p in parts if p is not None)


def normalize_whitespace(text: str) -> str:
    """
    Normalize whitespace in text.

    - Collapses multiple spaces to single space
    - Removes leading/trailing whitespace
    - Handles newlines

    Args:
        text: Text to normalize

    Returns:
        Normalized text
    """
    # Replace various whitespace patterns with single space
    normalized = re.sub(r"[ \t\r\n]+", " ", text)
    return normalized.strip()


def remove_control_chars(text: str) -> str:
    """
    Remove control characters from text.

    Args:
        text: Text to clean

    Returns:
        Text with control characters removed
    """
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", "", text)


def extract_json_from_text(text: str) -> dict[str, Any] | None:
    """
    Extract JSON from text, handling various formats.

    Supports:
    - Direct JSON
    - Markdown code blocks with json/python
    - JSON after markers

    Args:
        text: Text containing JSON

    Returns:
        Parsed JSON dict or None if parsing fails
    """
    import json

    text = text.strip()

    # Try direct JSON
    try:
        return json.loads(text)  # type: ignore[no-any-return]
    except json.JSONDecodeError:
        pass

    # Try markdown code blocks
    # ```json ... ```
    json_match = re.search(r"```(?:json|python)?\s*\n(.*?)\n```", text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))  # type: ignore[no-any-return]
        except json.JSONDecodeError:
            pass

    # Try to find first { ... } block
    brace_start = text.find("{")
    if brace_start >= 0:
        brace_count = 1
        brace_end = brace_start + 1
        while brace_count > 0 and brace_end < len(text):
            if text[brace_end] == "{":
                brace_count += 1
            elif text[brace_end] == "}":
                brace_count -= 1
            brace_end += 1

        if brace_count == 0:
            try:
                return json.loads(text[brace_start:brace_end])  # type: ignore[no-any-return]
            except json.JSONDecodeError:
                pass

    return None
