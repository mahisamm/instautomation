"""
Single-shot pipeline runner for debugging.

Examples:
    python scripts/run_once.py                  # process whatever is new in Drive
    python scripts/run_once.py --file <id>      # force-process one specific Drive file
"""

from __future__ import annotations

import argparse

from src.logger import setup_logging, logger
from src import state, orchestrator, drive_watcher


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--file", help="Drive file ID to force-process")
    args = p.parse_args()

    setup_logging()
    state.init_db()

    if args.file:
        files = drive_watcher.list_folder(limit=100)
        match = next((f for f in files if f["id"] == args.file), None)
        if not match:
            raise SystemExit(f"file {args.file} not found in watched folder")
        local = drive_watcher._download(match["id"], match["name"])  # type: ignore[attr-defined]
        event = {
            "drive_id": match["id"],
            "name": match["name"],
            "mime": match["mimeType"],
            "local_path": str(local),
        }
        draft_id = orchestrator.process_file(event)
        logger.info(f"done — draft_id={draft_id}")
    else:
        orchestrator.run_once()


if __name__ == "__main__":
    main()
