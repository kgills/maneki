"""The time of a report, and whether it can be trusted.

A Raspberry Pi has no clock battery. After a start its clock continues from
about where it stopped, minutes or hours ago, until it gets the time from
the network. The time since the start is right all along, so reports carry
that too, and the store uses it to correct the early ones (neko.store).
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

# systemd-timesyncd creates this when it has set the clock. It is gone after
# a restart.
SYNCED_FILE = Path("/run/systemd/timesync/synchronized")
BOOT_ID_FILE = Path("/proc/sys/kernel/random/boot_id")


class Clock:
    def __init__(
        self, synced_file: Path = SYNCED_FILE, boot_id_file: Path = BOOT_ID_FILE
    ):
        self._synced_file = synced_file
        try:
            self._boot_id = boot_id_file.read_text().strip()
        except OSError:
            self._boot_id = None  # not Linux

    def stamp(self) -> dict:
        """The time fields of a report heard now."""
        if self._boot_id is None:
            return {"time": _utc_now()}
        # Look for the file first: it appears after the clock is set, so a
        # time read later is right if the file was there.
        synced = self._synced_file.exists()
        return {
            "time": _utc_now(),
            "clock_synced": synced,
            "boot_id": self._boot_id,
            "uptime_s": round(time.monotonic(), 3),
        }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
