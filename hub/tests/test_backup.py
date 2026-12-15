import gzip
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest

from neko import backup
from neko.backup import BackupError, Rclone, back_up, backup_name, to_delete
from neko.store import Store

NOW = datetime(2026, 12, 15, 3, 30, tzinfo=timezone.utc)


class FakeRemote:
    """Stands in for rclone, with a folder as the remote."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.calls: list[list[str]] = []
        self.fail: str | None = None

    def run(self, args: list[str]) -> str:
        self.calls.append(args)
        i = 3 if args[1] == "--config" else 1
        command, rest = args[i], args[i + 1 :]
        if command == self.fail:
            raise BackupError("simulated failure")
        if command == "copyto":
            target = self.folder / rest[1].split("/", 1)[1]
            target.write_bytes(Path(rest[0]).read_bytes())
            return ""
        if command == "lsf":
            return "".join(f"{p.name}\n" for p in sorted(self.folder.iterdir()))
        if command == "deletefile":
            (self.folder / rest[0].split("/", 1)[1]).unlink()
            return ""
        raise AssertionError(args)


@pytest.fixture
def remote(tmp_path):
    folder = tmp_path / "remote"
    folder.mkdir()
    return FakeRemote(folder)


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "neko.db"
    Store(str(path)).close()
    db = sqlite3.connect(path)
    with db:
        db.executemany(
            "INSERT INTO report (time_ms, address, raw) VALUES (?, 'a', x'00')",
            [(i,) for i in range(500)],
        )
    db.close()
    return path


def rclone(remote):
    return Rclone("gdrive:neko", "rclone", "/x/rclone.conf", remote.run)


def restore(copy: Path, target: Path) -> list:
    target.write_bytes(gzip.decompress(copy.read_bytes()))
    db = sqlite3.connect(target)
    try:
        return db.execute("SELECT count(*), max(time_ms) FROM report").fetchall()
    finally:
        db.close()


def test_backup_uploads_a_copy_that_restores(database, remote, tmp_path):
    name = back_up(database, rclone(remote), tmp_path, keep=30, now=NOW)
    assert name == "neko-20261215T033000Z.db.gz"
    assert restore(remote.folder / name, tmp_path / "restored.db") == [(500, 499)]
    first = remote.calls[0]
    assert first[:4] == ["rclone", "--config", "/x/rclone.conf", "copyto"]
    assert first[5] == "gdrive:neko/" + name


def test_copy_is_one_file_without_a_log(database, remote, tmp_path):
    name = back_up(database, rclone(remote), tmp_path, keep=30, now=NOW)
    restored = tmp_path / "restored.db"
    restore(remote.folder / name, restored)
    db = sqlite3.connect(restored)
    assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    db.close()


def test_backup_while_the_store_writes(database, remote, tmp_path):
    stop = threading.Event()

    def write():
        db = sqlite3.connect(database)
        n = 1000
        while not stop.is_set():
            with db:
                db.execute(
                    "INSERT INTO report (time_ms, address, raw) VALUES (?, 'b', x'01')",
                    (n,),
                )
            n += 1
        db.close()

    writer = threading.Thread(target=write)
    writer.start()
    try:
        name = back_up(database, rclone(remote), tmp_path, keep=30, now=NOW)
    finally:
        stop.set()
        writer.join()
    count, _ = restore(remote.folder / name, tmp_path / "restored.db")[0]
    assert count >= 500


def test_temporary_files_are_removed(database, remote, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    back_up(database, rclone(remote), work, keep=30, now=NOW)
    remote.fail = "copyto"
    with pytest.raises(BackupError):
        back_up(database, rclone(remote), work, keep=30, now=NOW)
    assert list(work.iterdir()) == []


def test_missing_database_is_an_error_and_not_created(remote, tmp_path):
    missing = tmp_path / "missing.db"
    with pytest.raises(BackupError):
        back_up(missing, rclone(remote), tmp_path, keep=30, now=NOW)
    assert not missing.exists()
    assert remote.calls == []


def test_damaged_database_is_not_uploaded(remote, tmp_path):
    damaged = tmp_path / "neko.db"
    damaged.write_bytes(b"not a database" * 100)
    with pytest.raises(BackupError):
        back_up(damaged, rclone(remote), tmp_path, keep=30, now=NOW)
    assert remote.calls == []


def test_failed_upload_deletes_nothing(database, remote, tmp_path):
    old = remote.folder / "neko-20200101T000000Z.db.gz"
    for day in range(2, 6):
        (remote.folder / f"neko-202001{day:02}T000000Z.db.gz").write_bytes(b"x")
    old.write_bytes(b"x")
    remote.fail = "copyto"
    with pytest.raises(BackupError, match="rclone copyto"):
        back_up(database, rclone(remote), tmp_path, keep=1, now=NOW)
    assert len(list(remote.folder.iterdir())) == 5
    assert all(call[3] == "copyto" for call in remote.calls)


def test_upload_that_does_not_appear_deletes_nothing(database, tmp_path):
    folder = tmp_path / "remote"
    folder.mkdir()
    (folder / "neko-20200101T000000Z.db.gz").write_bytes(b"x")
    (folder / "neko-20200102T000000Z.db.gz").write_bytes(b"x")

    def run(args):
        return "" if args[1] == "copyto" else FakeRemote(folder).run(args)

    with pytest.raises(BackupError, match="not on"):
        back_up(database, Rclone("r:x", "rclone", None, run), tmp_path, 1, NOW)
    assert len(list(folder.iterdir())) == 2


def test_old_copies_are_deleted_after_upload(database, remote, tmp_path):
    for day in range(1, 6):
        (remote.folder / f"neko-202611{day:02}T033000Z.db.gz").write_bytes(b"x")
    back_up(database, rclone(remote), tmp_path, keep=2, now=NOW)
    assert sorted(p.name for p in remote.folder.iterdir()) == [
        "neko-20261101T033000Z.db.gz",  # first of November
        "neko-20261105T033000Z.db.gz",
        "neko-20261215T033000Z.db.gz",  # new, and first of December
    ]


def test_to_delete_keeps_newest_and_first_of_each_month():
    names = [f"neko-202611{d:02}T033000Z.db.gz" for d in range(1, 31)] + [
        f"neko-202612{d:02}T033000Z.db.gz" for d in range(1, 16)
    ]
    gone = to_delete(names, keep=10)
    kept = sorted(set(names) - set(gone))
    assert kept == sorted(
        ["neko-20261101T033000Z.db.gz"]
        + [f"neko-202612{d:02}T033000Z.db.gz" for d in (1, *range(6, 16))]
    )


def test_to_delete_ignores_other_files():
    names = [
        "notes.txt",
        "neko.db.gz",
        "neko-20261101T033000Z.db.gz.partial",
        "neko-20261101T033000Z.db.gz",
        "neko-20261102T033000Z.db.gz",
        "neko-20261103T033000Z.db.gz",
    ]
    assert to_delete(names, keep=1) == ["neko-20261102T033000Z.db.gz"]


def test_name_is_in_utc():
    local = datetime.fromisoformat("2026-12-14T21:30:00-06:00")
    assert backup_name(local) == "neko-20261215T033000Z.db.gz"


def test_rclone_without_config_file(remote):
    Rclone("gdrive:neko/", "rclone", None, remote.run).list()
    assert remote.calls == [["rclone", "lsf", "--files-only", "gdrive:neko"]]


def test_run_command_reports_rclone_errors(tmp_path):
    script = tmp_path / "rclone"
    script.write_text("#!/bin/sh\necho 'Failed to copy: token expired' >&2\nexit 7\n")
    script.chmod(0o755)
    with pytest.raises(BackupError, match="exit status 7: Failed to copy"):
        backup.run_command([str(script), "lsf", "x:"])


def test_run_command_missing_program():
    with pytest.raises(BackupError):
        backup.run_command(["/nonexistent/rclone", "lsf", "x:"])


def test_wait_for_clock(tmp_path):
    synced = tmp_path / "synchronized"
    with pytest.raises(BackupError, match="clock"):
        backup.wait_for_clock(synced, 0)
    synced.touch()
    backup.wait_for_clock(synced, 0)


def test_main_returns_1_on_failure(tmp_path, capsys):
    code = backup.main(
        [
            str(tmp_path / "missing.db"),
            "--remote",
            "x:y",
            "--rclone",
            "/nonexistent/rclone",
            "--no-clock-wait",
        ]
    )
    assert code == 1


def test_main_rejects_keep_0(tmp_path):
    with pytest.raises(SystemExit):
        backup.main([str(tmp_path / "x.db"), "--remote", "x:y", "--keep", "0"])
