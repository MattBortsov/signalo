"""Unit tests for backend.classification.fingerprint (VAC-02)."""
from __future__ import annotations

from backend.classification.fingerprint import compute_fingerprint, normalize


def test_normalize_none_empty():
    assert normalize(None) == ""
    assert normalize("") == ""


def test_normalize_lowercase_and_punct():
    assert normalize("Hello, World!") == "hello world"


def test_normalize_strips_mentions_and_urls():
    result = normalize("Apply via @hr_team or https://example.com/jobs")
    assert "@hr_team" not in result
    assert "example.com" not in result
    assert "apply via" in result


def test_fingerprint_is_16_hex():
    fp = compute_fingerprint("Acme", "Senior Dev", "We are hiring", "@hr")
    assert len(fp) == 16
    assert all(c in "0123456789abcdef" for c in fp)


def test_fingerprint_stable_across_whitespace_and_case():
    a = compute_fingerprint("Acme Co.", "Senior Python Dev", "We are hiring a senior python dev. Remote.", "@hr")
    b = compute_fingerprint("ACME CO", "  senior python dev  ", "We are hiring a senior python dev. Remote.", "@hr")
    assert a == b


def test_fingerprint_stable_across_channel_mentions():
    # Same vacancy reposted in another channel with different @channel mention
    a = compute_fingerprint("Acme", "Senior Dev", "Hiring at @channel_one. Apply via @hr.", "@hr")
    b = compute_fingerprint("Acme", "Senior Dev", "Hiring at @channel_two. Apply via @hr.", "@hr")
    assert a == b


def test_fingerprint_truncates_text_to_300():
    # Two texts identical for first 300 chars but diverge after — same fingerprint
    prefix = "x" * 300
    a = compute_fingerprint("c", "t", prefix + "AAAAAA", "k")
    b = compute_fingerprint("c", "t", prefix + "BBBBBB", "k")
    assert a == b


def test_fingerprint_distinct_for_different_vacancies():
    a = compute_fingerprint("Acme", "Senior Python Dev", "Backend remote 200k", "@hr_a")
    b = compute_fingerprint("Globex", "Junior Frontend", "React onsite Berlin", "@hr_b")
    assert a != b


def test_fingerprint_handles_none_fields():
    # Should not raise; empty strings replace None
    fp = compute_fingerprint(None, "title", None, None)
    assert len(fp) == 16
