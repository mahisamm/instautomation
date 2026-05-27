"""
Instagram Growth Automation — CLI entrypoint.

Usage:
    python main.py --once              # process whatever is in Drive and exit
    python main.py --daemon            # poll continuously + run webhook
    python main.py --once --dry-run    # do everything except the actual IG publish
    python main.py --once --no-whatsapp  # auto-approve drafts (testing only)
"""

from __future__ import annotations

import argparse
import sys

from src.config import settings
from src.logger import setup_logging, logger
from src import orchestrator


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="instagram-automation")
    p.add_argument("--once", action="store_true", help="Run one poll cycle and exit.")
    p.add_argument("--daemon", action="store_true", help="Run continuously (polling + webhook).")
    p.add_argument("--dry-run", action="store_true", help="Skip the actual IG publish.")
    p.add_argument("--no-whatsapp", action="store_true", help="Auto-approve drafts (testing).")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    settings.dry_run = args.dry_run
    settings.no_whatsapp = args.no_whatsapp
    setup_logging()

    if args.once:
        orchestrator.run_once()
        return 0
    if args.daemon:
        orchestrator.run_daemon()
        return 0
    logger.error("must specify --once or --daemon")
    return 2


if __name__ == "__main__":
    sys.exit(main())
