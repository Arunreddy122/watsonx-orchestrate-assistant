"""Shared input sanitisation and validation helpers."""

from datetime import date
import re

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_MULTISPACE_RE = re.compile(r"\s+")

MAX_MESSAGE_LENGTH = 1000
MAX_SESSION_ID_LENGTH = 100
MAX_TITLE_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 2000
MAX_REASON_LENGTH = 500


def sanitize_text(
    value,
    *,
    max_length: int,
    collapse_whitespace: bool = False,
) -> tuple[str | None, str | None]:
    """Sanitise a user-supplied string field.

    Returns ``(cleaned_text, error_message)``. On success ``error_message`` is
    ``None``; on failure ``cleaned_text`` is ``None``.
    """
    if not isinstance(value, str):
        return None, "must be a non-empty string."

    cleaned = _CONTROL_CHARS_RE.sub("", value)
    if collapse_whitespace:
        cleaned = _MULTISPACE_RE.sub(" ", cleaned)
    cleaned = cleaned.strip()

    if not cleaned:
        return None, "must be a non-empty string."

    if len(cleaned) > max_length:
        return None, f"must be at most {max_length} characters long."

    return cleaned, None


def sanitize_session_id(value) -> tuple[str | None, str | None]:
    """Validate and sanitise a chat session_id."""
    if value is None:
        return "default", None
    if not isinstance(value, str):
        return None, "session_id must be a string."

    cleaned = _CONTROL_CHARS_RE.sub("", value).strip()
    if not cleaned:
        return "default", None
    if len(cleaned) > MAX_SESSION_ID_LENGTH:
        return (
            None,
            f"session_id must be at most {MAX_SESSION_ID_LENGTH} characters long.",
        )
    if not _SESSION_ID_RE.match(cleaned):
        return (
            None,
            "session_id may only contain letters, numbers, dots, underscores, and hyphens.",
        )
    return cleaned, None


def sanitize_for_prompt(value: str, max_length: int = MAX_MESSAGE_LENGTH) -> str:
    """Strip control characters and collapse newlines before embedding in an LLM prompt."""
    cleaned = _CONTROL_CHARS_RE.sub("", value)
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip()
    return cleaned[:max_length]


def parse_positive_int(value) -> int | None:
    """Return value as a positive int (rejecting booleans), or None."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def parse_iso_date(value) -> date | None:
    """Parse a strict YYYY-MM-DD date string, or return None."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None
