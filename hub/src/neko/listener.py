"""Neko listener: report each Whisker report heard, once.

A Whisker repeats every report several times within a burst
(docs/protocol.md). The listener keeps the first copy of each report and
drops the repeats, keyed on the node address and BTHome packet id. Each
report is printed as a JSON line and, with --mqtt-host, published to the
broker (see neko.mqtt).

Normally run by the neko-listener systemd service (hub/deploy/). By hand,
as root:  sudo .venv/bin/neko-listen --mqtt-host localhost
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import socket
import sys
import time
from collections.abc import Callable

from . import __version__
from .bthome import DecodeError, Report, decode_advertisement
from .clock import Clock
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


def record(adv: Advertisement, report: Report, stamp: dict) -> dict:
    """Build the output record for one report. `stamp` is from Clock.stamp()."""
    out = {
        **stamp,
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


def run(
    scanner,
    dedupe: Deduplicator,
    out=sys.stdout,
    duration_s: float | None = None,
    publish: Callable[[dict], None] | None = None,
    clock: Clock | None = None,
) -> int:
    """Read advertisements from `scanner`; print, and publish, each report.

    Returns the number of reports, also when stopped by Ctrl-C or SIGTERM.
    """
    clock = clock or Clock()
    reported = 0
    decode_errors: set[str] = set()
    end = None if duration_s is None else time.monotonic() + duration_s
    try:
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
            rec = record(adv, report, clock.stamp())
            print(json.dumps(rec), file=out)
            out.flush()
            if publish is not None:
                publish(rec)
            reported += 1
    except KeyboardInterrupt:
        pass  # Ctrl-C, or SIGTERM via _stop_on_sigterm: a normal stop
    return reported


def _stop_on_sigterm(signum, frame):
    # systemd stops services with SIGTERM. Turn it into the same clean exit
    # as Ctrl-C, so the scan is switched off and MQTT says "offline".
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neko-listen",
        description="Print Whisker BTHome reports as JSON lines, and publish "
        "them to MQTT with --mqtt-host.",
    )
    parser.add_argument(
        "--device", type=int, default=0, help="HCI device index (default 0: hci0)"
    )
    parser.add_argument(
        "--active",
        action="store_true",
        help="send scan requests, for the Whisker power control prototype "
        "(default: listen only)",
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
    mqtt_group = parser.add_argument_group("MQTT")
    mqtt_group.add_argument(
        "--mqtt-host", help="broker to publish reports to (default: do not publish)"
    )
    mqtt_group.add_argument(
        "--mqtt-port", type=int, default=1883, help="broker port (default 1883)"
    )
    mqtt_group.add_argument(
        "--listener-id",
        default=socket.gethostname(),
        help="this listener's name in topics (default: the hostname)",
    )
    mqtt_group.add_argument(
        "--topic-prefix", default="maneki", help="first topic level (default maneki)"
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, _stop_on_sigterm)

    publisher = None
    if args.mqtt_host:
        from .mqtt import Publisher

        try:
            publisher = Publisher(
                args.mqtt_host, args.listener_id, args.mqtt_port, args.topic_prefix
            )
        except ValueError as e:
            parser.error(str(e))

    count = 0
    try:
        with Scanner(args.device, active=args.active) as scanner:
            if publisher is not None:
                publisher.start()
            log.info(
                "listening on hci%d (%s scan)",
                args.device,
                "active" if args.active else "passive",
            )
            count = run(
                scanner,
                Deduplicator(args.dedupe_window),
                sys.stdout,
                args.duration,
                publisher.publish_report if publisher is not None else None,
            )
    except HciError as e:
        log.error("%s", e)
        return 1
    except KeyboardInterrupt:
        pass
    finally:
        if publisher is not None:
            publisher.stop()
    log.info("stopped after %d reports", count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
