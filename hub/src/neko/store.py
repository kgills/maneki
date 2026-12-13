"""Neko store: keep every Whisker report in a SQLite database.

Runs on the main Neko. It subscribes to the reports that the listeners
publish (see neko.mqtt) and writes them in batches, to spare the SD card.
A report heard by several listeners is stored once, with the signal
strength at each listener.

Nothing is confirmed to the broker before it is on disk. If the store stops
or crashes, the broker keeps the reports and delivers them again, so a
report can arrive twice; the second copy changes nothing.

Normally run by the neko-store systemd service (hub/deploy/).
"""

from __future__ import annotations

import argparse
import json
import logging
import queue
import signal
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime

import paho.mqtt.client as paho

from . import __version__
from .mqtt import (
    DEFAULT_PORT,
    DEFAULT_PREFIX,
    KEEPALIVE_S,
    RECONNECT_MAX_S,
    RECONNECT_MIN_S,
    check_topic_level,
)

log = logging.getLogger("neko.store")

DEFAULT_FLUSH_S = 300.0

# Mosquitto sends at most 20 unconfirmed messages by default, then waits.
# Waiting for more than that before writing would stall delivery.
MAX_BATCH = 20

# The same advertisement from one node within this time is one report heard
# by several listeners. Packet ids come back only after hours.
SAME_REPORT_MS = 30_000

SCHEMA_VERSION = 1

# One column per decoded BTHome object, named as in the MQTT report.
VALUE_COLUMNS = {
    "packet_id": "INTEGER",
    "battery_pct": "INTEGER",
    "temperature_c": "REAL",
    "humidity_pct": "REAL",
    "voltage_v": "REAL",
    "opening": "INTEGER",
    "battery_low": "INTEGER",
    "moisture": "INTEGER",
    "moving": "INTEGER",
    "firmware": "TEXT",
}

SCHEMA = f"""
CREATE TABLE report (
    id INTEGER PRIMARY KEY,
    time_ms INTEGER NOT NULL,  -- UTC, milliseconds since 1970
    address TEXT NOT NULL,
    {", ".join(f"{name} {kind}" for name, kind in VALUE_COLUMNS.items())},
    raw BLOB NOT NULL  -- the whole advertisement
);
CREATE INDEX report_by_node ON report (address, time_ms);
CREATE TABLE reception (
    report_id INTEGER NOT NULL REFERENCES report (id),
    listener TEXT NOT NULL,
    rssi INTEGER,
    PRIMARY KEY (report_id, listener)
) WITHOUT ROWID;
PRAGMA user_version = {SCHEMA_VERSION};
"""


class BadReport(ValueError):
    """A message that is not a listener report."""


@dataclass(frozen=True)
class Reception:
    """One report as heard by one listener."""

    listener: str
    time_ms: int
    address: str
    rssi: int | None
    raw: bytes
    values: dict[str, int | float | str]


def parse_message(topic: str, payload: bytes) -> Reception:
    """Read one message from <prefix>/listener/<listener>/whisker/<address>."""
    levels = topic.split("/")
    if len(levels) != 5:
        raise BadReport(f"unexpected topic {topic!r}")
    try:
        record = json.loads(payload)
        when = datetime.fromisoformat(record["time"])
        if when.tzinfo is None:
            raise ValueError("time has no time zone")
        raw = bytes.fromhex(record["raw"])
        rssi = record.get("rssi")
        if rssi is not None and not (isinstance(rssi, int) and -128 <= rssi <= 127):
            raise ValueError("rssi is not a signal strength")
        values = {k: record[k] for k in VALUE_COLUMNS if k in record}
        for name, value in values.items():
            wanted = str if VALUE_COLUMNS[name] == "TEXT" else (int, float)
            if not isinstance(value, wanted):
                raise ValueError(f"{name} has the wrong type")
            if isinstance(value, int) and abs(value) >= 2**63:
                raise ValueError(f"{name} is too large for the database")
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as e:
        raise BadReport(f"{type(e).__name__}: {e}") from e
    return Reception(
        listener=levels[2],
        time_ms=round(when.timestamp() * 1000),
        address=levels[4],
        rssi=rssi,
        raw=raw,
        values=values,
    )


class Store:
    """The database."""

    def __init__(self, path: str):
        self._db = sqlite3.connect(path)
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            self._db.close()
            raise sqlite3.DatabaseError(
                f"database version {version} is newer than this program "
                f"supports ({SCHEMA_VERSION})"
            )
        # A power cut cannot damage a database in this mode, and each batch
        # is on the card before add() returns.
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = FULL")
        self._db.execute("PRAGMA foreign_keys = ON")
        if version == 0:
            self._db.executescript(f"BEGIN; {SCHEMA} COMMIT;")

    def close(self) -> None:
        self._db.close()

    def add(self, batch: list[Reception]) -> int:
        """Write a batch in one transaction. Returns how many reports are new."""
        with self._db:
            return sum(self._add_one(r) for r in batch)

    def _add_one(self, r: Reception) -> bool:
        row = self._db.execute(
            "SELECT id FROM report WHERE address = ? AND raw = ?"
            " AND time_ms BETWEEN ? AND ?",
            (r.address, r.raw, r.time_ms - SAME_REPORT_MS, r.time_ms + SAME_REPORT_MS),
        ).fetchone()
        if row is None:
            names = ["time_ms", "address", "raw", *r.values]
            marks = ", ".join("?" * len(names))
            report_id = self._db.execute(
                f"INSERT INTO report ({', '.join(names)}) VALUES ({marks})",
                (r.time_ms, r.address, r.raw, *r.values.values()),
            ).lastrowid
        else:
            report_id = row[0]
        self._db.execute(
            "INSERT OR IGNORE INTO reception VALUES (?, ?, ?)",
            (report_id, r.listener, r.rssi),
        )
        return row is None


class Collector:
    """Moves reports from the broker to the store."""

    def __init__(
        self,
        store: Store,
        host: str,
        port: int = DEFAULT_PORT,
        prefix: str = DEFAULT_PREFIX,
        flush_s: float = DEFAULT_FLUSH_S,
        client: paho.Client | None = None,
    ):
        self.store = store
        self.host = host
        self.port = port
        self.flush_s = flush_s
        prefix = check_topic_level(prefix, "topic prefix")
        self.topic = f"{prefix}/listener/+/whisker/+"
        # Filled by the MQTT thread and by stop(), which a signal handler
        # may call: SimpleQueue allows both.
        self._inbox: queue.SimpleQueue = queue.SimpleQueue()
        self._pending: list[tuple[int, int, Reception]] = []
        self._connection = 0

        if client is None:
            # A fixed id and a session that is not clean: the broker keeps
            # the subscription, and the reports, while the store is away.
            client = paho.Client(
                paho.CallbackAPIVersion.VERSION2,
                client_id="neko-store",
                clean_session=False,
                manual_ack=True,
            )
        self._client = client
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.reconnect_delay_set(RECONNECT_MIN_S, RECONNECT_MAX_S)

    def run(self) -> None:
        """Collect until stop() is called, then write what is left."""
        log.info("connecting to MQTT broker %s:%d", self.host, self.port)
        self._client.connect_async(self.host, self.port, KEEPALIVE_S)
        self._client.loop_start()
        try:
            self._collect()
        finally:
            self._client.disconnect()
            self._client.loop_stop()

    def stop(self) -> None:
        self._inbox.put(None)

    def _collect(self) -> None:
        deadline = None
        while True:
            timeout = None
            if deadline is not None:
                timeout = max(0.0, deadline - time.monotonic())
            try:
                item = self._inbox.get(timeout=timeout)
            except queue.Empty:
                self.flush()
                deadline = None
                continue
            if item is None:
                self.flush()
                return
            self._accept(*item)
            if len(self._pending) >= MAX_BATCH:
                self.flush()
            if not self._pending:
                deadline = None
            elif deadline is None:
                deadline = time.monotonic() + self.flush_s

    def _accept(self, connection: int, message_id: int, topic: str, data: bytes):
        try:
            reception = parse_message(topic, data)
        except BadReport as e:
            log.warning("ignored a message on %s: %s", topic, e)
            self._confirm(connection, message_id)
            return
        self._pending.append((connection, message_id, reception))

    def flush(self) -> None:
        """Write the waiting reports, then confirm them to the broker."""
        if not self._pending:
            return
        new = self.store.add([reception for _, _, reception in self._pending])
        log.info("stored %d new reports of %d received", new, len(self._pending))
        for connection, message_id, _ in self._pending:
            self._confirm(connection, message_id)
        self._pending.clear()

    def _confirm(self, connection: int, message_id: int) -> None:
        # Message ids start over with a connection. The broker sends what was
        # not confirmed again, so an old id must not confirm a new message.
        if connection == self._connection:
            self._client.ack(message_id, 1)

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.error("MQTT broker refused the connection: %s", reason_code)
            return
        log.info("connected to MQTT broker %s:%d", self.host, self.port)
        client.subscribe(self.topic, qos=1)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self._connection += 1
        if reason_code.is_failure:
            log.warning("lost the MQTT broker (%s); reconnecting", reason_code)

    def _on_message(self, client, userdata, message) -> None:
        self._inbox.put((self._connection, message.mid, message.topic, message.payload))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neko-store",
        description="Store the Whisker reports published to MQTT in a SQLite database.",
    )
    parser.add_argument("database", help="database file, created if missing")
    parser.add_argument("--mqtt-host", default="localhost", help="default: localhost")
    parser.add_argument("--mqtt-port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--topic-prefix", default=DEFAULT_PREFIX)
    parser.add_argument(
        "--flush-seconds",
        type=float,
        default=DEFAULT_FLUSH_S,
        help="longest time a report waits to be written (default 300)",
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        store = Store(args.database)
    except sqlite3.Error as e:
        log.error("%s: %s", args.database, e)
        return 1
    try:
        collector = Collector(
            store, args.mqtt_host, args.mqtt_port, args.topic_prefix, args.flush_seconds
        )
        for signum in (signal.SIGTERM, signal.SIGINT):
            signal.signal(signum, lambda *_: collector.stop())
        collector.run()
    except ValueError as e:
        parser.error(str(e))
    except sqlite3.Error as e:
        # Unconfirmed reports stay with the broker; systemd starts us again.
        log.error("%s: %s", args.database, e)
        return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
