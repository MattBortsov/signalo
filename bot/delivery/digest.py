"""Digest schedule parsing helper. Live digest dispatch lives in bot/delivery/loop.py."""

from __future__ import annotations

from datetime import datetime

MAX_DIGEST_SLOTS_PER_DAY = 4
MIN_DIGEST_SLOTS_PER_DAY = 1


def parse_digest_schedule(schedule: str) -> set[str]:
    parts = [part.strip() for part in schedule.split(",") if part.strip()]
    if not (MIN_DIGEST_SLOTS_PER_DAY <= len(parts) <= MAX_DIGEST_SLOTS_PER_DAY):
        raise ValueError("digest schedule must contain between 1 and 4 times")
    validated: set[str] = set()
    for part in parts:
        datetime.strptime(part, "%H:%M")
        validated.add(part)
    return validated
