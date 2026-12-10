"""Neko listener: print each Whisker report heard, once, as a JSON line.

A Whisker repeats every report several times within a burst
(docs/protocol.md). The listener prints the first copy of each report and
drops the repeats, keyed on the node address and BTHome packet id.

Run as root on the Pi:  sudo .venv/bin/neko-listen
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone

from . import __version__
from .bthome import DecodeError, Report, decode_advertisement
from .hci import Advertisement, HciError, Scanner

log = logging.getLogger("neko.listener")

# A Whisker burst lasts 1.5 s and reports come every 60 s. A repeat of the
# same packet id within this window is the same report.
DEFAULT_DEDUPE_WINDOW_S = 30.0


class Deduplicator:
    """Tell a new report from a repeat of one already seen."""

    def __init__(self, window_s: float = DEFAULT_DEDUPE_WINDOW_S):
        self.window_s = window_s
        self._last: dict[str, tuple[object, float]] = {}

    def is_new(self, address: str, key: object, now: float) -> bool:
        previous = self._last.get(address)
        self._last[address] = (key, now)
        if previous is None:
            return True
        previous_key, seen_at = previous
        # The packet id wraps at 255, so an old id can come back later.
        return previous_key != key or now - seen_at > self.window_s


def record(adv: Advertisement, report: Report, now: datetime) -> dict:
    """Build the output record for one report."""
    out = {
        "time": now.isoformat(timespec="milliseconds"),
        "address": adv.address,
        "rssi": adv.rssi,
        **report.values,
    }
    if report.trigger_based:
        out["trigger_based"] = True
    if report.unknown_object is not None:
        out["unknown_object"] = f"0x{report.unknown_object:02X}"
    out["raw"] = adv.data.hex()
    return out


def run(scanner, dedupe: Deduplicator, out=sys.stdout, duration_s=None) -> int:
    """Read advertisements from `scanner` and print reports. Returns a count."""
    reported = 0
    decode_errors: set[str] = set()
    end = None if duration_s is None else time.monotonic() + duration_s
    for adv in scanner:
        if end is not None and time.monotonic() > end:
            break
        try:
            report = decode_advertisement(adv.data)
        except DecodeError as e:
            if adv.address not in decode_errors:
                decode_errors.add(adv.address)
                log.warning("%s: cannot decode BTHome data: %s", adv.address, e)
            continue
        if report is None:
            continue
        key = report.packet_id if report.packet_id is not None else adv.data
        if not dedupe.is_new(adv.address, key, time.monotonic()):
            continue
        print(json.dumps(record(adv, report, datetime.now(timezone.utc))), file=out)
        out.flush()
        reported += 1
    return reported


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neko-listen",
        description="Print Whisker BTHome reports as JSON lines.",
    )
    parser.add_argument(
        "--device", type=int, default=0, help="HCI device index (default 0: hci0)"
    )
    parser.add_argument(
        "--duration",
        type=float,
        help="stop after this many seconds (default: run until interrupted)",
    )
    parser.add_argument(
        "--dedupe-window",
        type=float,
        default=DEFAULT_DEDUPE_WINDOW_S,
        help="seconds within which a repeated packet id is the same report",
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        with Scanner(args.device) as scanner:
            log.info("listening on hci%d", args.device)
            count = run(
                scanner, Deduplicator(args.dedupe_window), sys.stdout, args.duration
            )
    except HciError as e:
        log.error("%s", e)
        return 1
    except KeyboardInterrupt:
        return 0
    log.info("stopped after %d reports", count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
