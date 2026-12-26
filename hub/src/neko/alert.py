"""Neko alerts: notifications to the iPhone app when something needs a look.

Runs on the main Neko. It follows the reports on MQTT and, for each node in
/etc/neko/nodes.toml, notifies when:

- its temperature goes above temperature_max or below temperature_min, and
  once when it is back inside by --margin (1 C), so a reading that hovers
  at a limit does not notify every minute;
- it has sent nothing for --quiet-after minutes (15), and when it is heard
  again;
- it first reports battery_low;

and, once per boot, when Neko itself has just started, saying whether the
watchdog rebooted it. Unlisted nodes are ignored. Changes to the node list
take effect within a minute, with no restart.

Notifications go through Apple's push service (neko.apns) to every phone in
/var/lib/neko/devices.json, which the app fills through neko-api. Until the
APNs key is set up, they are only logged.

What has been notified (a node above its limit, quiet, battery low) is kept
in /var/lib/neko/alert-state.json, so a restart does not notify it again.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import queue
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import paho.mqtt.client as paho

from . import __version__
from .apns import ApnsError, Client, Credentials, alert_payload
from .devices import DEVICES_FILE, Devices
from .mqtt import (
    DEFAULT_PORT,
    DEFAULT_PREFIX,
    KEEPALIVE_S,
    RECONNECT_MAX_S,
    RECONNECT_MIN_S,
    check_topic_level,
)
from .rollout import NODES_FILE, Node, load_nodes
from .store import BadReport, parse_message
from .update import UpdateError

log = logging.getLogger("neko.alert")

QUIET_AFTER_S = 15 * 60
MARGIN_C = 1.0
# A report older than this when it arrives was queued by a listener that
# lost the broker; it still shows the node is alive, but its values are no
# news to notify about.
STALE_S = 10 * 60
# Neko counts as just started for this long after boot.
STARTED_S = 10 * 60
TICK_S = 30
STATE_FILE = Path("/var/lib/neko/alert-state.json")
WATCHDOG_FILE = Path("/var/lib/neko-watchdog/last-reboot")
BOOT_ID_FILE = Path("/proc/sys/kernel/random/boot_id")
UPTIME_FILE = Path("/proc/uptime")
DEFAULT_TOPIC = "com.kgills.maneki"


@dataclass(frozen=True)
class Message:
    title: str
    body: str
    address: str | None = None  # the node it is about, if any


@dataclass
class NodeAlerts:
    """What has been notified about one node."""

    temperature: str = "ok"  # ok, high or low
    battery_low: bool = False
    quiet: bool = False
    quiet_since: float | None = None  # when it was last heard, once quiet
    last_heard: float = 0.0  # not saved: a restart starts the wait again


def degrees(value: float) -> str:
    return f"{value:.1f} °C".replace(".0 °C", " °C")


def minutes(seconds: float) -> str:
    m = round(seconds / 60)
    if m < 120:
        return f"{m} min"
    return f"{m / 60:.0f} h"


class Alerter:
    """Decides what to notify; it sends nothing itself."""

    def __init__(
        self,
        nodes: list[Node],
        now: float,
        quiet_after_s: float = QUIET_AFTER_S,
        margin_c: float = MARGIN_C,
        saved: dict | None = None,
    ):
        self.quiet_after_s = quiet_after_s
        self.margin_c = margin_c
        self.alerts: dict[str, NodeAlerts] = {}
        for address, entry in (saved or {}).items():
            self.alerts[address] = NodeAlerts(
                temperature=entry.get("temperature", "ok"),
                battery_low=bool(entry.get("battery_low", False)),
                quiet=bool(entry.get("quiet", False)),
                quiet_since=entry.get("quiet_since"),
            )
        self.nodes: dict[str, Node] = {}
        self.set_nodes(nodes, now)

    def set_nodes(self, nodes: list[Node], now: float) -> None:
        self.nodes = {n.address: n for n in nodes}
        for address in self.nodes:
            alerts = self.alerts.setdefault(address, NodeAlerts())
            if not alerts.last_heard:
                alerts.last_heard = now  # a new node gets the full wait
        for address in list(self.alerts):
            if address not in self.nodes:
                del self.alerts[address]

    def saved(self) -> dict:
        return {
            a: {
                "temperature": n.temperature,
                "battery_low": n.battery_low,
                "quiet": n.quiet,
                "quiet_since": n.quiet_since,
            }
            for a, n in sorted(self.alerts.items())
        }

    def label(self, address: str) -> str:
        return self.nodes[address].name or address

    def report(
        self, address: str, time_ms: int, values: dict, now: float
    ) -> list[Message]:
        node = self.nodes.get(address)
        if node is None:
            return []
        alerts = self.alerts[address]
        messages = []
        if alerts.quiet:
            since = alerts.quiet_since
            body = f"It was quiet for {minutes(now - since)}." if since else ""
            messages.append(
                Message(f"{self.label(address)} is reporting again", body, address)
            )
            alerts.quiet = False
            alerts.quiet_since = None
        alerts.last_heard = now
        if now - time_ms / 1000 > STALE_S:
            return messages
        temperature = values.get("temperature_c")
        if isinstance(temperature, int | float):
            messages += self._temperature(node, alerts, float(temperature))
        battery_low = values.get("battery_low")
        if battery_low is not None:
            if battery_low and not alerts.battery_low:
                messages.append(
                    Message(
                        f"{self.label(address)}: battery low",
                        "Charge or replace its battery soon.",
                        address,
                    )
                )
            alerts.battery_low = bool(battery_low)
        return messages

    def _temperature(self, node: Node, alerts: NodeAlerts, t: float) -> list[Message]:
        high, low = node.temperature_max, node.temperature_min
        was = alerts.temperature
        now = was
        if high is not None and t > high:
            now = "high"
        elif low is not None and t < low:
            now = "low"
        elif was == "high" and (high is None or t <= high - self.margin_c):
            now = "ok"
        elif was == "low" and (low is None or t >= low + self.margin_c):
            now = "ok"
        alerts.temperature = now
        if now == was:
            return []
        name = node.name or node.address
        if now == "high":
            title = f"{name} is too warm"
            body = f"{degrees(t)}, above its limit of {degrees(high)}."
        elif now == "low":
            title = f"{name} is too cold"
            body = f"{degrees(t)}, below its limit of {degrees(low)}."
        else:
            title = f"{name} is back to normal"
            body = f"{degrees(t)}."
        return [Message(title, body, node.address)]

    def tick(self, now: float) -> list[Message]:
        messages = []
        for address, alerts in self.alerts.items():
            if not alerts.quiet and now - alerts.last_heard > self.quiet_after_s:
                alerts.quiet = True
                alerts.quiet_since = alerts.last_heard
                messages.append(
                    Message(
                        f"{self.label(address)} has gone quiet",
                        f"No report for {minutes(now - alerts.last_heard)}.",
                        address,
                    )
                )
        return messages


def startup_message(uptime_s: float, now: float, watchdog_reboot: float | None):
    """The notification for Neko's own start, or None if it is not a start."""
    if uptime_s > STARTED_S:
        return None  # only the service restarted
    boot = now - uptime_s
    if watchdog_reboot is not None and 0 <= boot - watchdog_reboot < STARTED_S:
        return Message(
            "Neko restarted",
            "The watchdog rebooted it after it lost the network.",
        )
    return Message("Neko started", f"It started {minutes(uptime_s)} ago.")


class Notifier:
    """Sends each message to every registered phone, or logs it."""

    def __init__(self, client: Client | None, devices: Devices):
        self.client = client
        self.devices = devices

    def send(self, message: Message) -> list[tuple[str, str]]:
        """(phone, outcome) for each registered phone."""
        log.info("notify: %s: %s", message.title, message.body)
        if self.client is None:
            log.info("not sent: no APNs key set up")
            return []
        phones = self.devices.all()
        if not phones:
            log.warning("not sent: no phone has registered (open the app)")
            return []
        payload = alert_payload(
            message.title,
            message.body,
            thread=message.address,
            **({"address": message.address} if message.address else {}),
        )
        outcomes = []
        for phone in phones:
            who = phone.name or phone.login
            try:
                result = self.client.send(phone.token, phone.environment, payload)
            except ApnsError as e:
                log.error("to %s: %s", who, e)
                outcomes.append((who, f"error: {e}"))
                continue
            if result.ok:
                outcomes.append((who, "sent"))
                continue
            log.warning("to %s: refused, %d %s", who, result.status, result.reason)
            outcomes.append((who, f"refused: {result.status} {result.reason}"))
            if result.gone:
                self.devices.forget(phone.token)
                log.info("forgot %s's token: the app must register again", who)
        return outcomes


# --- Running ------------------------------------------------------------------


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: Path, data: dict) -> None:
    temp = path.with_name(f".{path.name}.new")
    temp.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(temp, path)


def read_float(path: Path) -> float | None:
    try:
        return float(path.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None


@dataclass
class NodeFile:
    """The node list, read again when it changes."""

    path: Path
    mtime: float | None = None
    nodes: list[Node] = field(default_factory=list)

    def changed(self) -> bool:
        try:
            mtime = self.path.stat().st_mtime
        except FileNotFoundError:
            mtime = None
        if mtime == self.mtime:
            return False
        self.mtime = mtime
        try:
            self.nodes = load_nodes(self.path.read_text()) if mtime else []
        except UpdateError as e:
            log.error("%s; keeping the previous list", e)
            return False
        limits = sum(
            1
            for n in self.nodes
            if n.temperature_min is not None or n.temperature_max is not None
        )
        log.info("%d nodes listed, %d with temperature limits", len(self.nodes), limits)
        return True


def apns_client(args) -> Client | None:
    if not args.apns_key_id or not args.apns_team_id:
        log.warning(
            "no --apns-key-id and --apns-team-id: notifications are only logged"
        )
        return None
    if not os.access(args.apns_key, os.R_OK):
        log.warning("cannot read %s: notifications are only logged", args.apns_key)
        return None
    return Client(
        Credentials(args.apns_key, args.apns_key_id, args.apns_team_id, args.apns_topic)
    )


def run(args, clock: Callable[[], float] = time.time) -> int:
    prefix = check_topic_level(args.topic_prefix, "topic prefix")
    notifier = Notifier(apns_client(args), Devices(args.devices))
    node_file = NodeFile(args.nodes)
    node_file.changed()
    saved = read_json(args.state)
    alerter = Alerter(
        node_file.nodes,
        clock(),
        args.quiet_after * 60,
        args.margin,
        saved.get("nodes"),
    )

    boot_id = BOOT_ID_FILE.read_text().strip() if BOOT_ID_FILE.exists() else None
    pending: list[Message] = []
    if boot_id and saved.get("boot_id") != boot_id:
        uptime = read_float(UPTIME_FILE)
        if uptime is not None:
            started = startup_message(uptime, clock(), read_float(args.watchdog_state))
            if started:
                pending.append(started)

    def save() -> None:
        try:
            write_json(args.state, {"boot_id": boot_id, "nodes": alerter.saved()})
        except OSError as e:
            log.error("state not saved: %s", e)

    inbox: queue.Queue = queue.Queue()
    client = paho.Client(paho.CallbackAPIVersion.VERSION2)
    client.reconnect_delay_set(RECONNECT_MIN_S, RECONNECT_MAX_S)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.warning("broker refused the connection: %s", reason_code)
            return
        client.subscribe(f"{prefix}/listener/+/whisker/+", qos=0)

    client.on_connect = on_connect
    client.on_message = lambda c, u, m: inbox.put((m.topic, m.payload))
    client.connect_async(args.mqtt_host, args.mqtt_port, KEEPALIVE_S)
    client.loop_start()
    log.info(
        "following reports on %s; quiet after %d min", args.mqtt_host, args.quiet_after
    )

    next_tick = clock() + TICK_S
    try:
        while True:
            for message in pending:
                notifier.send(message)
            if pending:
                save()
            pending = []
            try:
                topic, payload = inbox.get(timeout=max(0.1, next_tick - clock()))
            except queue.Empty:
                topic = None
            before = alerter.saved()
            if topic is not None:
                try:
                    r = parse_message(topic, payload)
                except BadReport as e:
                    log.debug("ignored %s: %s", topic, e)
                else:
                    pending += alerter.report(r.address, r.time_ms, r.values, clock())
            if clock() >= next_tick:
                next_tick = clock() + TICK_S
                if node_file.changed():
                    alerter.set_nodes(node_file.nodes, clock())
                pending += alerter.tick(clock())
            if alerter.saved() != before:
                save()
    except KeyboardInterrupt:
        return 0
    finally:
        client.disconnect()
        client.loop_stop()


def test(args) -> int:
    client = apns_client(args)
    if client is None:
        print("no APNs key set up: see hub/README.md, Alerts", file=sys.stderr)
        return 1
    devices = Devices(args.devices)
    if not devices.all():
        print("no phone has registered: open the Maneki app first", file=sys.stderr)
        return 1
    outcomes = Notifier(client, devices).send(
        Message("Test from Neko", "Notifications from Neko reach this phone.")
    )
    for who, outcome in outcomes:
        print(f"{who}: {outcome}")
    return 0 if outcomes and all(o == "sent" for _, o in outcomes) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neko-alert",
        description="Notify the iPhone app about temperature limits, quiet "
        "nodes, low batteries and Neko's own restarts.",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="run",
        choices=["run", "test"],
        help="run: follow the reports (the service); test: send a test notification",
    )
    parser.add_argument("--nodes", type=Path, default=NODES_FILE, help="node list")
    parser.add_argument(
        "--devices", type=Path, default=DEVICES_FILE, help="registered phones"
    )
    parser.add_argument(
        "--state", type=Path, default=STATE_FILE, help="what has been notified"
    )
    parser.add_argument(
        "--quiet-after",
        type=float,
        default=QUIET_AFTER_S / 60,
        help=f"minutes without a report before a node counts as quiet "
        f"(default {QUIET_AFTER_S // 60})",
    )
    parser.add_argument(
        "--margin",
        type=float,
        default=MARGIN_C,
        help=f"degrees C back inside a limit to be OK again (default {MARGIN_C})",
    )
    parser.add_argument("--apns-key", type=Path, default=Path("/etc/neko/apns.p8"))
    parser.add_argument("--apns-key-id", help="the APNs key's Key ID")
    parser.add_argument("--apns-team-id", help="the Apple developer Team ID")
    parser.add_argument(
        "--apns-topic", default=DEFAULT_TOPIC, help="the app's bundle ID"
    )
    parser.add_argument("--watchdog-state", type=Path, default=WATCHDOG_FILE)
    parser.add_argument("--mqtt-host", default="localhost")
    parser.add_argument("--mqtt-port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--topic-prefix", default=DEFAULT_PREFIX)
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.quiet_after <= 0 or args.margin < 0:
        parser.error("--quiet-after must be above 0 and --margin not below 0")
    if args.command == "test":
        return test(args)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
