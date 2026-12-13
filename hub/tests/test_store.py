import json
import sqlite3
from types import SimpleNamespace

import pytest

from neko import bthome, store
from neko.store import BadReport, Collector, Store, parse_message

NODE = "E6:F2:F5:CF:46:18"
RAW = "0201061016d2fc4000080202080c1211f2000100"
RECORD = {
    "time": "2026-12-12T02:40:08.900+00:00",
    "address": NODE,
    "rssi": -35,
    "packet_id": 8,
    "temperature_c": 20.5,
    "voltage_v": 4.37,
    "firmware": "0.1.0",
    "raw": RAW,
    "listener": "neko-0",
}


def topic(listener="neko-0", address=NODE):
    return f"maneki/listener/{listener}/whisker/{address}"


def reception(listener="neko-0", **changes):
    return parse_message(topic(listener), json.dumps({**RECORD, **changes}).encode())


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "neko.db")


def rows(path, sql):
    db = sqlite3.connect(path)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


def test_report_is_stored(path):
    db = Store(path)
    assert db.add([reception()]) == 1
    assert rows(
        path,
        "SELECT time_ms, address, packet_id, temperature_c, humidity_pct,"
        " firmware, raw FROM report",
    ) == [(1797043208900, NODE, 8, 20.5, None, "0.1.0", bytes.fromhex(RAW))]
    assert rows(path, "SELECT listener, rssi FROM reception") == [("neko-0", -35)]


def test_every_decoded_object_has_a_column():
    decoded = {spec.key for spec in bthome.OBJECTS.values()} | {"firmware"}
    assert decoded == set(store.VALUE_COLUMNS)


def test_second_listener_adds_a_reception_only(path):
    db = Store(path)
    late = reception("neko-1", time="2026-12-12T02:40:09.200+00:00", rssi=-80)
    assert db.add([reception(), late]) == 1
    assert rows(path, "SELECT count(*) FROM report") == [(1,)]
    assert rows(path, "SELECT listener, rssi FROM reception ORDER BY listener") == [
        ("neko-0", -35),
        ("neko-1", -80),
    ]


def test_redelivery_changes_nothing(path):
    db = Store(path)
    db.add([reception()])
    assert db.add([reception()]) == 0
    assert rows(path, "SELECT count(*) FROM reception") == [(1,)]


def test_same_packet_id_hours_later_is_a_new_report(path):
    db = Store(path)
    assert db.add([reception(), reception(time="2026-12-12T07:02:00+00:00")]) == 2


def test_failed_batch_leaves_nothing_behind(path):
    db = Store(path)
    bad = reception(time="2026-12-12T03:00:00+00:00")
    object.__setattr__(bad, "raw", None)
    with pytest.raises(sqlite3.IntegrityError):
        db.add([reception(), bad])
    assert rows(path, "SELECT count(*) FROM report") == [(0,)]


def test_reopening_keeps_the_data(path):
    db = Store(path)
    db.add([reception()])
    db.close()
    assert Store(path).add([reception()]) == 0


def test_newer_database_is_refused(path):
    Store(path).close()
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(sqlite3.DatabaseError, match="newer"):
        Store(path)


@pytest.mark.parametrize(
    "payload",
    [
        b"not json",
        b"\xff\xfe",
        b"[]",
        b"null",
        b"{}",
        json.dumps({**RECORD, "time": "2026-12-12T02:40:08"}).encode(),
        json.dumps({**RECORD, "raw": "xyz"}).encode(),
        json.dumps({**RECORD, "rssi": "loud"}).encode(),
        json.dumps({**RECORD, "temperature_c": {"a": 1}}).encode(),
        json.dumps({**RECORD, "packet_id": 2**70}).encode(),
    ],
)
def test_bad_messages_are_refused(payload):
    with pytest.raises(BadReport):
        parse_message(topic(), payload)


class FakeClient:
    def __init__(self):
        self.acked = []
        self.subscribed = []

    def reconnect_delay_set(self, min_delay, max_delay):
        pass

    def connect_async(self, host, port, keepalive):
        pass

    def loop_start(self):
        pass

    def loop_stop(self):
        pass

    def disconnect(self):
        pass

    def subscribe(self, topic, qos):
        self.subscribed.append((topic, qos))

    def ack(self, mid, qos):
        self.acked.append(mid)


def collector(path, **kwargs):
    client = FakeClient()
    return Collector(Store(path), "localhost", client=client, **kwargs), client


def deliver(c, mid, payload=None, **changes):
    if payload is None:
        payload = json.dumps({**RECORD, **changes}).encode()
    c._on_message(None, None, SimpleNamespace(mid=mid, topic=topic(), payload=payload))


def test_subscribes_on_every_connect(path):
    c, client = collector(path)
    c._on_connect(client, None, None, SimpleNamespace(is_failure=False), None)
    assert client.subscribed == [("maneki/listener/+/whisker/+", 1)]


def test_stop_writes_and_then_confirms(path):
    c, client = collector(path)
    deliver(c, 1)
    deliver(c, 2, time="2026-12-12T02:41:10+00:00")
    c.stop()
    c.run()
    assert client.acked == [1, 2]
    assert rows(path, "SELECT count(*) FROM report") == [(2,)]


def test_nothing_is_confirmed_if_writing_fails(path):
    c, client = collector(path)

    def fail(batch):
        raise sqlite3.OperationalError("disk full")

    c.store.add = fail
    deliver(c, 1)
    c.stop()
    with pytest.raises(sqlite3.OperationalError):
        c.run()
    assert client.acked == []


def test_bad_message_is_confirmed_so_it_does_not_come_back(path, caplog):
    c, client = collector(path)
    deliver(c, 7, payload=b"junk")
    c.stop()
    c.run()
    assert client.acked == [7]
    assert "ignored a message" in caplog.text


def test_reports_from_a_lost_connection_are_stored_but_not_confirmed(path):
    c, client = collector(path)
    deliver(c, 1)
    c._on_disconnect(client, None, None, SimpleNamespace(is_failure=True), None)
    deliver(c, 1)  # the broker sends it again
    c.stop()
    c.run()
    assert client.acked == [1]
    assert rows(path, "SELECT count(*) FROM report") == [(1,)]


def test_a_full_batch_is_written_at_once(path, monkeypatch):
    monkeypatch.setattr(store, "MAX_BATCH", 2)
    c, _ = collector(path, flush_s=3600)
    sizes = []
    c.store.add = lambda batch: sizes.append(len(batch)) or len(batch)
    for mid in range(5):
        deliver(c, mid)
    c.stop()
    c.run()
    assert sizes == [2, 2, 1]


def test_waiting_reports_are_written_after_the_flush_time(path):
    c, client = collector(path, flush_s=0.01)
    add = c.store.add

    def add_then_stop(batch):
        c.stop()
        return add(batch)

    c.store.add = add_then_stop
    deliver(c, 1)
    c.run()  # would hang if the flush time were ignored
    assert client.acked == [1]
