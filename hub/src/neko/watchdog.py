"""Neko watchdog: bring the Pi's network back when it stops working.

A Raspberry Pi Zero 2 W shares one radio chip between Wi-Fi and Bluetooth.
Its Wi-Fi has stopped passing traffic while the rest of the Pi ran on, and
then only a power cycle brought it back; from away, that means no app and no
SSH until someone at home pulls the plug.

The watchdog checks every minute that the router answers a ping. After a
few failed checks in a row it turns Wi-Fi off and on again; if the router
still does not answer after some minutes, it reboots the Pi. A check that
succeeds starts the count again.

Reboots are limited, so that a router that is off for hours does not make
the Pi reboot over and over: never in the first minutes after the Pi
started, and at most one per --reboot-every. The time of the last reboot is
kept in a file, so the limit holds across the reboot itself.
"""

from __future__ import annotations

import argparse
import enum
import logging
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import __version__

log = logging.getLogger("neko.watchdog")

ROUTE_FILE = Path("/proc/net/route")
UPTIME_FILE = Path("/proc/uptime")
RTF_GATEWAY = 0x2


class Action(enum.Enum):
    NONE = "none"
    RECONNECT = "reconnect"
    REBOOT = "reboot"


@dataclass(frozen=True)
class Policy:
    reconnect_after: int = 3  # failed checks before turning Wi-Fi off and on
    reboot_after: int = 10  # failed checks before rebooting
    min_uptime_s: float = 900.0  # no reboot sooner than this after boot
    reboot_every_s: float = 3600.0  # at most one reboot in this time
    reboot: bool = True  # False: only turn Wi-Fi off and on


class Watchdog:
    """Decides what to do after each check; it runs nothing itself."""

    def __init__(self, policy: Policy, last_reboot: float | None = None):
        self.policy = policy
        self.last_reboot = last_reboot
        self.failures = 0

    def step(self, ok: bool, now: float, uptime_s: float) -> Action:
        if ok:
            if self.failures:
                log.info("network back after %d failed checks", self.failures)
            self.failures = 0
            return Action.NONE
        self.failures += 1
        if self.failures >= self.policy.reboot_after and self.may_reboot(now, uptime_s):
            return Action.REBOOT
        if self.failures % self.policy.reconnect_after == 0:
            return Action.RECONNECT
        return Action.NONE

    def may_reboot(self, now: float, uptime_s: float) -> bool:
        if not self.policy.reboot or uptime_s < self.policy.min_uptime_s:
            return False
        last = self.last_reboot
        # A last reboot in the future means the clock was wrong at one of
        # the two times; do not let that block reboots for good.
        return last is None or last > now or now - last >= self.policy.reboot_every_s


def default_gateway(route_table: str) -> str | None:
    """The default route's gateway from the text of /proc/net/route."""
    for line in route_table.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 4 or fields[1] != "00000000":
            continue
        if not int(fields[3], 16) & RTF_GATEWAY:
            continue
        raw = bytes.fromhex(fields[2])
        return ".".join(str(b) for b in reversed(raw))
    return None


def read_last_reboot(path: Path) -> float | None:
    try:
        return float(path.read_text().strip())
    except (OSError, ValueError):
        return None


def write_last_reboot(path: Path, when: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{when:.0f}\n")


def run(args: list[str], timeout: float = 30.0) -> bool:
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.error("%s: %s", args[0], e)
        return False
    if done.returncode != 0:
        detail = done.stderr.strip().splitlines()[-1:] or [""]
        log.error("%s: exit status %d %s", " ".join(args), done.returncode, detail[0])
        return False
    return True


def ping(target: str) -> bool:
    """True if target answers at least one of three pings."""
    try:
        done = subprocess.run(
            ["ping", "-n", "-q", "-c", "3", "-W", "2", target],
            capture_output=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def reconnect_wifi() -> None:
    log.warning("turning Wi-Fi off and on")
    run(["nmcli", "radio", "wifi", "off"])
    time.sleep(3)
    run(["nmcli", "radio", "wifi", "on"])


def updating() -> bool:
    """True while neko-update runs: a reboot would cut a transfer short."""
    try:
        done = subprocess.run(
            ["pgrep", "-f", "bin/neko-update( |$)"], capture_output=True, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def uptime() -> float:
    return float(UPTIME_FILE.read_text().split()[0])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neko-watchdog",
        description="Turn Wi-Fi off and on, then reboot, when the router "
        "stops answering.",
    )
    parser.add_argument(
        "--target", help="address to ping (default: the default route's gateway)"
    )
    parser.add_argument(
        "--interval", type=float, default=60.0, help="seconds between checks"
    )
    default = Policy()
    parser.add_argument(
        "--reconnect-after",
        type=int,
        default=default.reconnect_after,
        help="failed checks before turning Wi-Fi off and on, and again after "
        f"each as many more (default {default.reconnect_after})",
    )
    parser.add_argument(
        "--reboot-after",
        type=int,
        default=default.reboot_after,
        help=f"failed checks before rebooting (default {default.reboot_after})",
    )
    parser.add_argument(
        "--reboot-every",
        type=float,
        default=default.reboot_every_s,
        help="seconds: at most one reboot in this time "
        f"(default {default.reboot_every_s:.0f})",
    )
    parser.add_argument(
        "--min-uptime",
        type=float,
        default=default.min_uptime_s,
        help="seconds after boot before a reboot is allowed "
        f"(default {default.min_uptime_s:.0f})",
    )
    parser.add_argument(
        "--no-reboot", action="store_true", help="only turn Wi-Fi off and on"
    )
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path("/var/lib/neko-watchdog"),
        help="where the time of the last reboot is kept",
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.reconnect_after < 1 or args.reboot_after < 1:
        parser.error("--reconnect-after and --reboot-after must be at least 1")

    policy = Policy(
        reconnect_after=args.reconnect_after,
        reboot_after=args.reboot_after,
        min_uptime_s=args.min_uptime,
        reboot_every_s=args.reboot_every,
        reboot=not args.no_reboot,
    )
    state = args.state_dir / "last-reboot"
    watchdog = Watchdog(policy, read_last_reboot(state))
    log.info(
        "checking %s every %.0f s; Wi-Fi off and on after %d failures%s",
        args.target or "the default gateway",
        args.interval,
        policy.reconnect_after,
        "" if args.no_reboot else f", reboot after {policy.reboot_after}",
    )
    while True:
        target = args.target or default_gateway(ROUTE_FILE.read_text())
        ok = target is not None and ping(target)
        action = watchdog.step(ok, time.time(), uptime())
        if not ok:
            log.warning(
                "%s did not answer (%d checks in a row)",
                target or "no default route; the router",
                watchdog.failures,
            )
        if action is Action.REBOOT and updating():
            log.warning("not rebooting while neko-update runs")
            due = watchdog.failures % policy.reconnect_after == 0
            action = Action.RECONNECT if due else Action.NONE
        if action is Action.RECONNECT:
            reconnect_wifi()
        elif action is Action.REBOOT:
            log.warning("rebooting: no network for %d checks", watchdog.failures)
            write_last_reboot(state, time.time())
            if run(["systemctl", "reboot"]):
                return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
