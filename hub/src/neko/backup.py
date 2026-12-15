"""Neko backup: copy the main Neko's database to Google Drive, or elsewhere.

Runs on the main Neko, normally once a night from the neko-backup systemd
timer (hub/deploy/). Each run:

1. copies the database with SQLite's backup function, which is safe while
   the store is writing (a plain file copy is not),
2. checks the copy and compresses it,
3. uploads it with rclone to a remote such as gdrive:maneki-backup,
4. deletes old copies there: it keeps the newest few and the first of
   each month.

It deletes only files whose names it made itself, and only after an upload
has succeeded. The rclone settings, with the sign-in, are in a file of their
own; see hub/README.md.
"""

from __future__ import annotations

import argparse
import gzip
import logging
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .clock import SYNCED_FILE

log = logging.getLogger("neko.backup")

DEFAULT_KEEP = 30

# Wait this long for the clock after a start: each copy is named after the
# time, and an old time would make a new copy look old.
CLOCK_WAIT_S = 600.0

NAME_FORMAT = "neko-%Y%m%dT%H%M%SZ.db.gz"
NAME_PATTERN = re.compile(r"^neko-(\d{8}T\d{6}Z)\.db\.gz$")


class BackupError(Exception):
    """A backup that did not complete."""


Runner = Callable[[list[str]], str]


def snapshot(database: Path, copy: Path) -> None:
    """Copy a database that may be in use, and check the copy."""
    # mode=rw: a missing database is an error, not a new empty one.
    try:
        source = sqlite3.connect(f"file:{database}?mode=rw", uri=True)
    except sqlite3.Error as e:
        raise BackupError(f"{database}: {e}") from e
    try:
        target = sqlite3.connect(copy)
        try:
            source.backup(target)
            # One self-contained file, without a write-ahead log.
            target.execute("PRAGMA journal_mode = DELETE")
            result = target.execute("PRAGMA integrity_check").fetchall()
        finally:
            target.close()
    except sqlite3.Error as e:
        raise BackupError(f"{database}: {e}") from e
    finally:
        source.close()
    if result != [("ok",)]:
        raise BackupError(f"the copy failed its check: {result[:5]}")


def compress(path: Path, compressed: Path) -> None:
    with path.open("rb") as source, gzip.open(compressed, "wb") as target:
        shutil.copyfileobj(source, target)


def backup_name(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime(NAME_FORMAT)


def to_delete(names: Iterable[str], keep: int) -> list[str]:
    """Old copies: all but the newest `keep`, and the first of each month.

    Names that this program did not make are never in the result.
    """
    copies = sorted(n for n in names if NAME_PATTERN.match(n))
    first_of_month: dict[str, str] = {}
    for name in copies:
        month = NAME_PATTERN.match(name).group(1)[:6]
        first_of_month.setdefault(month, name)
    kept = set(copies[-keep:] if keep > 0 else []) | set(first_of_month.values())
    return [n for n in copies if n not in kept]


def wait_for_clock(synced_file: Path, timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    while not synced_file.exists():
        if time.monotonic() >= deadline:
            raise BackupError("the clock has not been set from the network")
        time.sleep(5)


class Rclone:
    """The rclone commands that a backup needs."""

    def __init__(self, remote: str, program: str, config: str | None, run: Runner):
        self.remote = remote.rstrip("/")
        self._base = [program] + (["--config", config] if config else [])
        self._run = run

    def upload(self, path: Path, name: str) -> None:
        self._call("copyto", str(path), f"{self.remote}/{name}")

    def list(self) -> list[str]:
        out = self._call("lsf", "--files-only", self.remote)
        return [line for line in out.splitlines() if line]

    def delete(self, name: str) -> None:
        self._call("deletefile", f"{self.remote}/{name}")

    def _call(self, command: str, *args: str) -> str:
        try:
            return self._run([*self._base, command, *args])
        except BackupError as e:
            raise BackupError(f"rclone {command}: {e}") from e


def run_command(args: list[str]) -> str:
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise BackupError(f"{args[0]}: {e}") from e
    if done.returncode != 0:
        # rclone's own messages; they do not contain the sign-in.
        detail = done.stderr.strip().splitlines()[-3:]
        raise BackupError(f"exit status {done.returncode}: {' / '.join(detail)}")
    return done.stdout


def back_up(
    database: Path,
    rclone: Rclone,
    work_dir: Path | None,
    keep: int,
    now: datetime | None = None,
) -> str:
    """Make, upload and prune. Returns the name of the new copy."""
    name = backup_name(now or datetime.now(timezone.utc))
    with tempfile.TemporaryDirectory(dir=work_dir, prefix="neko-backup-") as tmp:
        copy = Path(tmp) / "neko.db"
        compressed = Path(tmp) / name
        snapshot(database, copy)
        compress(copy, compressed)
        log.info(
            "copied %s: %d bytes, %d compressed",
            database,
            copy.stat().st_size,
            compressed.stat().st_size,
        )
        rclone.upload(compressed, name)
    names = rclone.list()
    if name not in names:
        raise BackupError(f"{name} is not on {rclone.remote} after the upload")
    log.info("uploaded %s to %s", name, rclone.remote)
    for old in to_delete(names, keep):
        rclone.delete(old)
        log.info("deleted the old copy %s", old)
    return name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neko-backup",
        description="Copy the Neko database to a remote with rclone.",
    )
    parser.add_argument("database", type=Path)
    parser.add_argument(
        "--remote", required=True, help="rclone remote and folder, e.g. gdrive:neko"
    )
    parser.add_argument("--rclone-config", help="rclone settings file")
    parser.add_argument("--rclone", default="rclone", help="the rclone program")
    parser.add_argument(
        "--keep",
        type=int,
        default=DEFAULT_KEEP,
        help=f"newest copies to keep, besides one a month (default {DEFAULT_KEEP})",
    )
    parser.add_argument(
        "--work-dir", type=Path, help="for the temporary copy (default: system's)"
    )
    parser.add_argument(
        "--no-clock-wait",
        action="store_true",
        help="do not wait for the clock to be set from the network",
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.keep < 1:
        parser.error("--keep must be at least 1")

    rclone = Rclone(args.remote, args.rclone, args.rclone_config, run_command)
    try:
        if not args.no_clock_wait:
            wait_for_clock(SYNCED_FILE, CLOCK_WAIT_S)
        back_up(args.database, rclone, args.work_dir, args.keep)
    except BackupError as e:
        log.error("backup failed: %s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
