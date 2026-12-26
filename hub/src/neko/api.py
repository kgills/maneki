"""Neko API: what the iPhone app shows, as JSON over HTTP.

Runs on the main Neko. It listens on 127.0.0.1 only; `tailscale serve`
publishes it over HTTPS to the devices in your tailnet, at home or away
(hub/README.md). Tailscale tells it who is asking, in the
Tailscale-User-Login header, which it removes from requests that carry
their own. A request is answered only if that login was given with
--allow-user. Anything else that can reach 127.0.0.1 on the Pi could send
the header too, so the Pi must run nothing untrusted.

Endpoints, all JSON (docs in hub/README.md):

    GET  /api/v1/me        the caller's Tailscale login
    GET  /api/v1/status    Neko, its listeners and the last backup
    GET  /api/v1/nodes     every node: latest report, signal, whether quiet
    GET  /api/v1/firmware  releases, the newest one's plan, the rollout
    GET  /api/v1/rollout   the current or last rollout's progress
    POST /api/v1/rollout   start one: {"tag": "fw-vX.Y.Z"} (neko.api_firmware)
    POST /api/v1/devices   register the phone for notifications (neko.alert):
                           {"token": hex, "environment": "production" or
                           "sandbox", "name": the phone's name}

A POST must carry the X-Neko-Client header. Tailscale vouches for the
device, not the program, so without it any web page open on the phone
could post to the API; a browser sends a custom header to another site
only if the site allows it in a CORS answer, which this API never gives.

Live state comes from MQTT: listener status (retained) and every report.
At start, each node's last report comes from the store's database, which
lags by up to its flush interval.
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import paho.mqtt.client as paho

from . import __version__
from .devices import DEVICES_FILE, Device, DeviceError, Devices, check
from .mqtt import (
    DEFAULT_PORT,
    DEFAULT_PREFIX,
    KEEPALIVE_S,
    ONLINE,
    RECONNECT_MAX_S,
    RECONNECT_MIN_S,
    check_topic_level,
)
from .store import SAME_REPORT_MS, VALUE_COLUMNS, BadReport, Reception, parse_message

log = logging.getLogger("neko.api")

DEFAULT_HTTP_PORT = 8080
# Reports come every 60 s: three missed and the node counts as quiet.
QUIET_S = 185
# Nodes not heard for this long are left out, unless listed.
FORGET_S = 30 * 24 * 3600
LOGIN_HEADER = "Tailscale-User-Login"
CLIENT_HEADER = "X-Neko-Client"
MAX_BODY = 4096
NAME_HEADER = "Tailscale-User-Name"
BACKUP_SERVICE = "neko-backup.service"


def iso(ms: int | None) -> str | None:
    if ms is None:
        return None
    when = datetime.fromtimestamp(ms / 1000, timezone.utc)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


# --- State ----------------------------------------------------------------------


@dataclass
class NodeState:
    time_ms: int
    values: dict
    rssi: dict[str, int | None] = field(default_factory=dict)


@dataclass
class ListenerState:
    online: bool
    since_ms: int | None  # None: unknown, as when only the retained status is seen


class State:
    """What is known now. Updated from MQTT threads, read from HTTP ones."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self._lock = threading.Lock()
        self._clock = clock
        self.started_ms = round(clock() * 1000)
        self.nodes: dict[str, NodeState] = {}
        self.listeners: dict[str, ListenerState] = {}

    def now_ms(self) -> int:
        return round(self._clock() * 1000)

    def add_reception(self, r: Reception) -> None:
        with self._lock:
            node = self.nodes.get(r.address)
            same = (
                node is not None
                and abs(r.time_ms - node.time_ms) <= SAME_REPORT_MS
                and r.values.get("packet_id") == node.values.get("packet_id")
            )
            if same:
                node.rssi[r.listener] = r.rssi
            elif node is None or r.time_ms > node.time_ms:
                self.nodes[r.address] = NodeState(
                    r.time_ms, dict(r.values), {r.listener: r.rssi}
                )

    def set_listener(self, listener: str, online: bool, retained=False) -> None:
        """A listener's status; retained if the broker kept it from before."""
        with self._lock:
            old = self.listeners.get(listener)
            if old is None or old.online != online:
                since = None if retained else self.now_ms()
                self.listeners[listener] = ListenerState(online, since)

    def snapshot(self) -> tuple[dict[str, NodeState], dict[str, ListenerState]]:
        with self._lock:
            nodes = {
                a: NodeState(n.time_ms, dict(n.values), dict(n.rssi))
                for a, n in self.nodes.items()
            }
            return nodes, dict(self.listeners)


def load_latest(db: Path, since_ms: int) -> dict[str, NodeState]:
    """Each node's last stored report since since_ms, with its receptions."""
    columns = ", ".join(f"r.{c}" for c in VALUE_COLUMNS)
    query = f"""
        SELECT r.id, r.address, r.time_ms, {columns}
        FROM report r
        JOIN (SELECT address, MAX(time_ms) AS t FROM report
              WHERE time_ms >= ? GROUP BY address) last
          ON r.address = last.address AND r.time_ms = last.t
    """
    nodes: dict[str, NodeState] = {}
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10) as conn:
        for row in conn.execute(query, (since_ms,)):
            report_id, address, time_ms, *values = row
            named = {
                name: value
                for name, value in zip(VALUE_COLUMNS, values, strict=True)
                if value is not None
            }
            rssi = dict(
                conn.execute(
                    "SELECT listener, rssi FROM reception WHERE report_id = ?",
                    (report_id,),
                )
            )
            nodes[address] = NodeState(time_ms, named, rssi)
    return nodes


# --- MQTT -----------------------------------------------------------------------


class Feed:
    """Keeps State up to date from the broker."""

    def __init__(
        self,
        state: State,
        host: str,
        port: int = DEFAULT_PORT,
        prefix: str = DEFAULT_PREFIX,
        client: paho.Client | None = None,
    ):
        prefix = check_topic_level(prefix, "topic prefix")
        self.state = state
        self.host = host
        self.port = port
        self.topics = [f"{prefix}/listener/+/status", f"{prefix}/listener/+/whisker/+"]
        self._client = client or paho.Client(paho.CallbackAPIVersion.VERSION2)
        self._client.reconnect_delay_set(RECONNECT_MIN_S, RECONNECT_MAX_S)
        self._client.on_connect = self._on_connect
        self._client.on_message = self.on_message

    def start(self) -> None:
        self._client.connect_async(self.host, self.port, KEEPALIVE_S)
        self._client.loop_start()

    def stop(self) -> None:
        self._client.disconnect()
        self._client.loop_stop()

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.warning("broker refused the connection: %s", reason_code)
            return
        for topic in self.topics:
            client.subscribe(topic, qos=0)

    def on_message(self, client, userdata, message) -> None:
        levels = message.topic.split("/")
        if len(levels) == 4 and levels[3] == "status":
            online = message.payload.decode() == ONLINE
            retained = bool(getattr(message, "retain", False))
            self.state.set_listener(levels[2], online, retained)
            return
        try:
            self.state.add_reception(parse_message(message.topic, message.payload))
        except BadReport as e:
            log.debug("ignored %s: %s", message.topic, e)


# --- What the endpoints answer ------------------------------------------------


def node_list(text: str) -> dict[str, dict]:
    """address -> name, variant, test and limits, from the node list's text."""
    from .rollout import load_nodes

    return {
        n.address: {
            "name": n.name or None,
            "variant": n.variant,
            "test": n.test,
            "temperature_min": n.temperature_min,
            "temperature_max": n.temperature_max,
        }
        for n in load_nodes(text)
    }


UNLISTED = {
    "name": None,
    "variant": None,
    "test": False,
    "temperature_min": None,
    "temperature_max": None,
}


def nodes_answer(
    nodes: dict[str, NodeState],
    listeners: dict[str, ListenerState],
    listed: dict[str, dict],
    now_ms: int,
) -> list[dict]:
    answer = []
    for address in sorted(set(nodes) | set(listed)):
        node = nodes.get(address)
        info = listed.get(address, UNLISTED)
        if node is None:
            age_s = None
        else:
            age_s = max(0, (now_ms - node.time_ms) // 1000)
            if age_s > FORGET_S and address not in listed:
                continue
        values = dict(node.values) if node else {}
        answer.append(
            {
                "address": address,
                **info,
                "listed": address in listed,
                "last_heard": iso(node.time_ms) if node else None,
                "age_s": age_s,
                "quiet": age_s is None or age_s > QUIET_S,
                "firmware": values.pop("firmware", None),
                "packet_id": values.pop("packet_id", None),
                "values": values,
                "receptions": [
                    {
                        "listener": listener,
                        "rssi": rssi,
                        "listener_online": listener in listeners
                        and listeners[listener].online,
                    }
                    for listener, rssi in sorted((node.rssi if node else {}).items())
                ],
            }
        )
    # Names first, in order; then unnamed nodes by address.
    answer.sort(key=lambda n: (n["name"] is None, (n["name"] or "").lower()))
    return answer


def backup_state(run: Callable[..., subprocess.CompletedProcess] = subprocess.run):
    """When the backup service last finished, and how, from systemd."""
    try:
        result = run(
            [
                "systemctl",
                "show",
                BACKUP_SERVICE,
                "--property=Result,ExecMainExitTimestamp",
                "--timestamp=unix",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    fields = dict(
        line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
    )
    finished = fields.get("ExecMainExitTimestamp", "")
    if result.returncode != 0 or not finished.startswith("@"):
        return None
    try:
        finished_ms = int(finished[1:]) * 1000
    except ValueError:
        return None
    return {"finished": iso(finished_ms), "result": fields.get("Result")}


def status_answer(state: State, backup: dict | None) -> dict:
    _, listeners = state.snapshot()
    return {
        "neko": {"version": __version__, "api_started": iso(state.started_ms)},
        "listeners": [
            {"id": name, "online": ls.online, "since": iso(ls.since_ms)}
            for name, ls in sorted(listeners.items())
        ],
        "backup": backup,
    }


# --- HTTP -----------------------------------------------------------------------


class Api:
    """The answers, apart from HTTP."""

    def __init__(
        self,
        state: State,
        allowed: set[str],
        nodes_file: Path | None,
        backup: Callable[[], dict | None] = backup_state,
        firmware=None,
        devices: Devices | None = None,
    ):
        self.state = state
        self.allowed = {login.lower() for login in allowed}
        self.nodes_file = nodes_file
        self.backup = backup
        self.firmware = firmware  # api_firmware.Firmware, or None for none
        self.devices = devices  # where phones register for notifications

    def listed_nodes(self) -> list:
        """The node list, as rollout.Node."""
        from .rollout import load_nodes

        if self.nodes_file is None:
            return []
        try:
            return load_nodes(self.nodes_file.read_text())
        except FileNotFoundError:
            return []

    def running(self) -> dict[str, str | None]:
        nodes, _ = self.state.snapshot()
        return {a: n.values.get("firmware") for a, n in nodes.items()}

    def listed(self) -> dict[str, dict]:
        if self.nodes_file is None:
            return {}
        try:
            return node_list(self.nodes_file.read_text())
        except FileNotFoundError:
            return {}

    def refused(self, path: str, headers) -> tuple[int, dict] | None:
        login = headers.get(LOGIN_HEADER)
        if not login:
            return HTTPStatus.UNAUTHORIZED, {"error": "not through Tailscale"}
        if login.lower() not in self.allowed:
            log.warning("refused %s for %s", path, login)
            return HTTPStatus.FORBIDDEN, {"error": f"{login} is not allowed"}
        return None

    def handle_post(self, path: str, headers, body: bytes) -> tuple[int, dict]:
        refused = self.refused(path, headers)
        if refused:
            return refused
        if not headers.get(CLIENT_HEADER):
            return HTTPStatus.FORBIDDEN, {"error": f"{CLIENT_HEADER} header missing"}
        path = path.split("?", 1)[0].rstrip("/")
        if path == "/api/v1/devices" and self.devices is not None:
            return self.register(headers.get(LOGIN_HEADER), body)
        if path == "/api/v1/rollout" and self.firmware is not None:
            login = headers.get(LOGIN_HEADER)
            status, answer = self.firmware.request(body, login)
            if status == HTTPStatus.ACCEPTED:
                log.info("rollout of %s requested by %s", answer["tag"], login)
            return status, answer
        return HTTPStatus.NOT_FOUND, {"error": f"no such endpoint: {path}"}

    def register(self, login: str, body: bytes) -> tuple[int, dict]:
        try:
            data = json.loads(body or b"{}")
            if not isinstance(data, dict):
                raise DeviceError("send a JSON object")
            token, environment, name = check(
                data.get("token"), data.get("environment"), data.get("name")
            )
        except (ValueError, RecursionError) as e:  # DeviceError is a ValueError
            return HTTPStatus.BAD_REQUEST, {"error": str(e)}
        device = Device(token, environment, login, name, iso(self.state.now_ms()))
        try:
            self.devices.register(device)
        except OSError as e:
            log.error("device not saved: %s", e)
            return HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "not saved on Neko"}
        log.info("%s registered %s for notifications", login, name or "a phone")
        return HTTPStatus.OK, {"registered": True}

    def handle(self, path: str, headers) -> tuple[int, dict | list | None]:
        refused = self.refused(path, headers)
        if refused:
            return refused
        path = path.split("?", 1)[0].rstrip("/")
        if self.firmware is not None:
            if path == "/api/v1/firmware":
                return HTTPStatus.OK, self.firmware.overview()
            if path == "/api/v1/rollout":
                return HTTPStatus.OK, self.firmware.rollout()
        if path == "/api/v1/me":
            login = headers.get(LOGIN_HEADER)
            return HTTPStatus.OK, {"login": login, "name": headers.get(NAME_HEADER)}
        if path == "/api/v1/status":
            return HTTPStatus.OK, status_answer(self.state, self.backup())
        if path == "/api/v1/nodes":
            nodes, listeners = self.state.snapshot()
            listed = self.listed()
            return HTTPStatus.OK, nodes_answer(
                nodes, listeners, listed, self.state.now_ms()
            )
        return HTTPStatus.NOT_FOUND, {"error": f"no such endpoint: {path}"}


class Handler(BaseHTTPRequestHandler):
    server_version = f"neko-api/{__version__}"
    api: Api  # set on the subclass made by serve()

    def do_GET(self) -> None:  # noqa: N802 (http.server's naming)
        self.answer(lambda: self.api.handle(self.path, self.headers))

    def do_POST(self) -> None:  # noqa: N802
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body"})
            return
        body = self.rfile.read(length)
        self.answer(lambda: self.api.handle_post(self.path, self.headers, body))

    def answer(self, handle: Callable[[], tuple[int, object]]) -> None:
        try:
            status, body = handle()
        except Exception as e:  # one bad request must not stop the server
            log.exception("error answering %s", self.path)
            status, body = HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(e)}
        self.send_json(status, body)

    def send_json(self, status: int, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        log.debug("%s %s", self.address_string(), format % args)


def serve(api: Api, bind: str, port: int) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"api": api})
    server = ThreadingHTTPServer((bind, port), handler)
    server.daemon_threads = True
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neko-api", description="Serve Neko's state to the iPhone app."
    )
    parser.add_argument("database", type=Path, help="the store's database")
    parser.add_argument(
        "--allow-user",
        action="append",
        default=[],
        metavar="LOGIN",
        help="Tailscale login allowed to use the API (repeat for more)",
    )
    parser.add_argument(
        "--nodes", type=Path, default=Path("/etc/neko/nodes.toml"), help="node list"
    )
    parser.add_argument(
        "--repo", default="kgills/maneki", help="GitHub repository of the releases"
    )
    parser.add_argument(
        "--rollout-dir",
        type=Path,
        default=Path("/var/lib/neko/rollout"),
        help="where rollout requests and progress go (neko-rollout.path)",
    )
    parser.add_argument(
        "--devices",
        type=Path,
        default=DEVICES_FILE,
        help="where phones register for notifications (neko-alert)",
    )
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT)
    parser.add_argument("--mqtt-host", default="localhost")
    parser.add_argument("--mqtt-port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--topic-prefix", default=DEFAULT_PREFIX)
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not args.allow_user:
        log.warning("no --allow-user given: every request will be refused")

    state = State()
    try:
        since = state.now_ms() - FORGET_S * 1000
        for address, node in load_latest(args.database, since).items():
            state.nodes[address] = node
        log.info("%d nodes from the database", len(state.nodes))
    except sqlite3.Error as e:
        log.warning("database not read (%s): live reports only", e)
    feed = Feed(state, args.mqtt_host, args.mqtt_port, args.topic_prefix)
    feed.start()
    from .api_firmware import Firmware, Releases

    api = Api(state, set(args.allow_user), args.nodes, devices=Devices(args.devices))
    api.firmware = Firmware(
        Releases(args.repo), api.listed_nodes, api.running, args.rollout_dir
    )
    server = serve(api, args.bind, args.port)
    log.info("listening on %s:%d", args.bind, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        feed.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
