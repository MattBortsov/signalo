"""Admin CLI for TG Vacancy Monitor.

Subcommands:
  seed --channel @username    Insert a source channel row (idempotent).

Falls back to SEED_CHANNEL env var if --channel is not provided.

Run from repo root or from backend/ — must have PYTHONPATH including the
project root so `shared.*` resolves. Inside the container PYTHONPATH=/app
already.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

# Allow running as `python backend/manage.py ...` from repo root
_repo_root = Path(__file__).resolve().parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from sqlalchemy import select  # noqa: E402

from shared.database import async_session_factory  # noqa: E402
from shared.models import SourceChannel  # noqa: E402


async def seed_channel(username: str) -> int:
    """Insert SourceChannel(username=...) if not present. Returns exit code."""
    if not username:
        print("ERROR: empty channel username", file=sys.stderr)
        return 2
    async with async_session_factory() as session:
        existing = await session.execute(
            select(SourceChannel).where(SourceChannel.username == username)
        )
        if existing.scalar_one_or_none() is not None:
            print(f"Channel {username} already exists — skipping")
            return 0
        channel = SourceChannel(username=username, is_active=True)
        session.add(channel)
        await session.commit()
        print(f"Seeded channel: {username}")
        return 0


def _build_parser() -> tuple[argparse.ArgumentParser, argparse.ArgumentParser]:
    parser = argparse.ArgumentParser(prog="manage.py", description="Admin CLI for TG Vacancy Monitor")
    sub = parser.add_subparsers(dest="command", required=True)
    seed_cmd = sub.add_parser("seed", help="Seed a source channel (idempotent)")
    seed_cmd.add_argument(
        "--channel",
        default=None,
        help="Telegram channel username (e.g. @example_channel). Falls back to $SEED_CHANNEL.",
    )
    return seed_cmd, parser


def main(argv: list[str] | None = None) -> int:
    _, parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "seed":
        username = args.channel or os.environ.get("SEED_CHANNEL")
        if not username:
            print("ERROR: --channel arg or SEED_CHANNEL env var required", file=sys.stderr)
            return 2
        return asyncio.run(seed_channel(username))
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
