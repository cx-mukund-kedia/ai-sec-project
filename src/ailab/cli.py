"""The single command-line entry point: ``ailab run | reset | export-progress | self-test``.

WHY argparse and not a CLI framework: four subcommands do not justify another
dependency in an app whose install has to work offline from a small lockfile.

All output is plain ASCII so it prints on any Windows console code page.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from ailab import __version__
from ailab.config import (
    BANNER_TEXT,
    DEFAULT_DATA_DIR_NAME,
    DEFAULT_HOST,
    DEFAULT_PORT,
    UNSAFE_BIND_FLAG,
    Settings,
)
from ailab.labs.loader import ManifestError, discover_labs
from ailab.netguard import UnsafeBindError, check_bind, is_loopback
from ailab.paths import PathEscapeError, confine, ensure_data_dir
from ailab.progress import build_progress_summary
from ailab.selftest import run_self_test
from ailab.store import Store, StoreError

ENV_DATA_DIR = "AILAB_DATA_DIR"


def _default_data_dir() -> Path:
    return Path(os.environ.get(ENV_DATA_DIR) or Path.cwd() / DEFAULT_DATA_DIR_NAME)


def build_parser() -> argparse.ArgumentParser:
    """Define the command line. Kept separate so tests can inspect it."""
    parser = argparse.ArgumentParser(
        prog="ailab",
        description=f"AI Security Lab {__version__}. {BANNER_TEXT}",
    )
    parser.add_argument("--version", action="version", version=f"ailab {__version__}")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=f"where progress is stored (default: ./{DEFAULT_DATA_DIR_NAME} or ${ENV_DATA_DIR})",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="start the lab web app on this machine")
    run.add_argument("--host", default=DEFAULT_HOST, help=f"default {DEFAULT_HOST}")
    run.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"default {DEFAULT_PORT}")
    run.add_argument(
        UNSAFE_BIND_FLAG,
        dest="acknowledged_vulnerable",
        action="store_true",
        help="required to listen on anything other than loopback",
    )

    reset = commands.add_parser("reset", help="erase all progress and sandbox state")
    reset.add_argument("--yes", action="store_true", help="do not ask for confirmation")

    export = commands.add_parser("export-progress", help="print progress as JSON")
    export.add_argument(
        "--out",
        default=None,
        help="write to this file name inside the data directory instead of stdout",
    )

    commands.add_parser("self-test", help="check that this install works and is safe")
    return parser


def _settings(args: argparse.Namespace) -> Settings:
    return Settings(
        host=getattr(args, "host", DEFAULT_HOST),
        port=getattr(args, "port", DEFAULT_PORT),
        data_dir=args.data_dir or _default_data_dir(),
        acknowledged_vulnerable=getattr(args, "acknowledged_vulnerable", False),
    )


def cmd_run(settings: Settings) -> int:
    try:
        check_bind(settings.host, settings.acknowledged_vulnerable)
    except UnsafeBindError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    # Imported here so 'reset', 'export-progress' and '--help' stay instant.
    import uvicorn

    from ailab.web.app import create_app

    app = create_app(settings)
    lines = [f"*** {BANNER_TEXT} ***"]
    if not is_loopback(settings.host):
        lines.append(f"*** WARNING: listening on {settings.host}, reachable from other hosts. ***")
    lines.append(f"AI Security Lab {__version__} at http://{settings.host}:{settings.port}")
    lines.append(f"Progress is stored in {settings.data_dir}")
    # Flushed explicitly: when stdout is a pipe (docker logs, CI) Python buffers,
    # and the safety banner must not sit unseen in a buffer while the server runs.
    print("\n".join(lines), flush=True)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning")
    return 0


def cmd_reset(settings: Settings, assume_yes: bool) -> int:
    if not settings.db_path.exists():
        print("Nothing to reset: no progress database yet.")
        return 0
    if not assume_yes:
        answer = input(f"Erase ALL progress in {settings.db_path}? Type 'yes' to confirm: ")
        if answer.strip().lower() != "yes":
            print("Cancelled. Nothing was changed.")
            return 1
    store = Store(settings.db_path)
    store.init()
    store.reset()
    print("Progress, sandbox state, quiz results and the audit log were erased.")
    return 0


def cmd_export(settings: Settings, out_name: str | None) -> int:
    ensure_data_dir(settings.data_dir)
    store = Store(settings.db_path)
    store.init()
    summary = build_progress_summary(store, discover_labs())
    document = summary.model_dump_json(indent=2)
    if out_name is None:
        print(document)
        return 0
    try:
        target = confine(settings.data_dir, out_name)
    except PathEscapeError as exc:
        print(f"error: {exc}. --out takes a file name inside the data directory.", file=sys.stderr)
        return 2
    target.write_text(document + "\n", encoding="utf-8")
    print(f"Wrote {target}")
    return 0


def cmd_self_test(settings: Settings) -> int:
    results = run_self_test(settings)
    for result in results:
        print(f"[{'PASS' if result.passed else 'FAIL'}] {result.name}: {result.detail}")
    failed = [result for result in results if not result.passed]
    print(f"{len(results) - len(failed)} of {len(results)} checks passed.")
    return 1 if failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments, run one command, return a process exit code."""
    args = build_parser().parse_args(argv)
    settings = _settings(args)
    try:
        if args.command == "run":
            return cmd_run(settings)
        if args.command == "reset":
            return cmd_reset(settings, assume_yes=args.yes)
        if args.command == "export-progress":
            return cmd_export(settings, args.out)
        return cmd_self_test(settings)
    except (ManifestError, StoreError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
