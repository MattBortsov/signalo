"""Vacancy cross-channel deduplication fingerprint (VAC-02).

fingerprint = xxhash64_hex(normalize(company) + "|" + normalize(title) +
                           "|" + normalize(text[:300]) + "|" + normalize(contact))

Normalization (decided in 02-CONTEXT.md):
  NFC → lowercase → strip @mentions → strip URLs → strip punctuation →
  collapse whitespace → strip ends.
Missing fields use empty string (no __unknown__ placeholder).
"""
from __future__ import annotations

import re
import unicodedata

import xxhash

__all__ = ["compute_fingerprint", "normalize"]

_MENTION_RE = re.compile(r"@\w+")
_URL_RE = re.compile(r"https?://\S+")
# Strip everything that is NOT a letter/digit/whitespace (keeps unicode letters incl. Cyrillic)
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WS_RE = re.compile(r"\s+")


def normalize(s: str | None) -> str:
    """Per-CONTEXT normalization rules. Empty / None → ''."""
    if not s:
        return ""
    s = unicodedata.normalize("NFC", s)
    s = s.lower()
    s = _MENTION_RE.sub(" ", s)
    s = _URL_RE.sub(" ", s)
    s = _PUNCT_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s)
    return s.strip()


def compute_fingerprint(
    company: str | None,
    title: str | None,
    text: str | None,
    contact: str | None,
) -> str:
    """16-char hex xxhash64 of the normalized concatenation. Stable & deterministic."""
    text_slice = (text or "")[:300]
    parts = [
        normalize(company),
        normalize(title),
        normalize(text_slice),
        normalize(contact),
    ]
    joined = "|".join(parts)
    return xxhash.xxh64(joined.encode("utf-8")).hexdigest()
