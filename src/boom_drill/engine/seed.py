"""Single-word seed detection and normalization."""

from __future__ import annotations

import re

SINGLE_WORD_SEED_RE = re.compile(r"^[A-Za-z][A-Za-z0-9'\-]{1,48}$")


def clean_seed_input(raw: str) -> str:
    """Strip surrounding whitespace and matched outer quotes from a raw user input."""
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'"', "'"}:
        cleaned = cleaned[1:-1].strip()
    return cleaned


def is_single_word_seed(raw: str) -> bool:
    """Return True iff raw input is a bare single seed term suitable for expansion.

    Matches tokens like ``"narcissism"``, ``"self-efficacy"``, or ``"father-hunger"``
    (2 to 49 characters, no internal whitespace). Applies only at root creation.
    """
    cleaned = clean_seed_input(raw)
    if not cleaned or any(ch.isspace() for ch in cleaned):
        return False
    return bool(SINGLE_WORD_SEED_RE.fullmatch(cleaned))
