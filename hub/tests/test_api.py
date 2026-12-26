import json
import subprocess
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from neko import api
from neko.api import (
    Api,
    Feed,
    ListenerState,
    NodeState,
    State,
    backup_state,
    iso,
    load_latest,
    nodes_answer,
)
from neko.store import Reception, Store

DESK = "E6:F2:F5:CF:46:18"
LAMP = "C0:11:22:33:44:55"
T0 = 1_798_000_000_000  # ms
ME = {"Tailscale-User-Login": "Me@Example.com", "Tailscale-User-Name": "Me"}


def reception(listener="neko-0", time_ms=T0, rssi=-70, packet_id=1, **values):
    return Reception(
        listener=listener,
        time_ms=time_ms,
        address=DESK,
        rssi=rssi,
        raw=b"\x01",
        values={"packet_id": packet_id, "temperature_c": 21.5, **values},
    )


class Clock:
    def __init__(self, ms):
        self.ms = ms

    def __call__(self):
        return self.ms / 1000


def test_iso():
    assert iso(None) is None
    assert iso(0) == "1970-01-01T00:00:00Z"


# --- State ----------------------------------------------------------------------


def test_same_report_from_two_listeners_merges():
    state = State(Clock(T0))
    state.add_reception(reception("neko-0", rssi=-70))
    state.add_reception(reception("neko-1", time_ms=T0 + 400, rssi=-85))
    nodes, _ = state.snapshot()
    assert nodes[DESK].rssi == {"neko-0": -70, "neko-1": -85}
    assert nodes[DESK].time_ms == T0


def test_newer_report_replaces_and_older_is_ignored():
    state = State(Clock(T0))
    state.add_reception(reception(packet_id=1))
    state.add_reception(reception("neko-1", time_ms=T0 + 61_000, packet_id=2))
    state.add_reception(reception(time_ms=T0 - 61_000, packet_id=0))
    nodes, _ = state.snapshot()
    assert nodes[DESK].values["packet_id"] == 2
    assert nodes[DESK].rssi == {"neko-1": -70}


def test_snapshot_is_a_copy():
    state = State(Clock(T0))
    state.add_reception(reception())
    nodes, _ = state.snapshot()
    nodes[DESK].rssi["x"] = 1
    assert "x" not in state.snapshot()[0][DESK].rssi


def test_listener_since_changes_only_on_change():
    clock = Clock(T0)
    state = State(clock)
    state.set_listener("neko-0", True)
    clock.ms += 5000
    state.set_listener("neko-0", True)
    assert state.listeners["neko-0"].since_ms == T0
    state.set_listener("neko-0", False)
    assert state.listeners["neko-0"] == ListenerState(False, T0 + 5000)


# --- Database -------------------------------------------------------------------


def test_load_latest(tmp_path):
    db = tmp_path / "neko.db"
    store = Store(db)
    store.add([reception(packet_id=1), reception(time_ms=T0 + 61_000, packet_id=2)])
    store.add([reception("neko-1", time_ms=T0 + 61_300, packet_id=2, rssi=-90)])
    store.close()
    nodes = load_latest(db, T0 - 1)
    assert set(nodes) == {DESK}
    node = nodes[DESK]
    assert node.time_ms == T0 + 61_000
    assert node.values == {"packet_id": 2, "temperature_c": 21.5}
    assert node.rssi == {"neko-0": -70, "neko-1": -90}
    assert load_latest(db, T0 + 100_000) == {}


def test_load_latest_missing_database(tmp_path):
    import sqlite3

    with pytest.raises(sqlite3.Error):
        load_latest(tmp_path / "none.db", 0)


# --- MQTT -----------------------------------------------------------------------


def message(topic, payload):
    return SimpleNamespace(topic=topic, payload=payload)


def test_feed_updates_state():
    state = State(Clock(T0))
    feed = Feed(
        state,
        "localhost",
        client=SimpleNamespace(reconnect_delay_set=lambda a, b: None),
    )
    status = SimpleNamespace(
        topic="maneki/listener/neko-0/status", payload=b"online", retain=True
    )
    feed.on_message(None, None, status)
    report = {
        "time": "2026-12-24T22:14:56.799+00:00",
        "raw": "01",
        "rssi": -72,
        "packet_id": 85,
        "voltage_v": 4.375,
        "firmware": "0.1.0",
    }
    topic = f"maneki/listener/neko-0/whisker/{DESK}"
    feed.on_message(None, None, message(topic, json.dumps(report).encode()))
    feed.on_message(None, None, message(topic, b"not json"))
    nodes, listeners = state.snapshot()
    assert listeners["neko-0"] == ListenerState(True, None)
    assert nodes[DESK].values["firmware"] == "0.1.0"
    assert nodes[DESK].rssi == {"neko-0": -72}
    feed.on_message(None, None, message("maneki/listener/neko-0/status", b"offline"))
    assert state.snapshot()[1]["neko-0"] == ListenerState(False, T0)


# --- Answers --------------------------------------------------------------------


def test_nodes_answer():
    nodes = {
        DESK: NodeState(
            T0, {"packet_id": 3, "firmware": "0.1.0", "voltage_v": 4.3}, {"neko-0": -60}
        )
    }
    listeners = {"neko-0": ListenerState(True, T0)}
    listed = {
        DESK: {
            "name": "desk",
            "variant": "slot",
            "test": True,
            "temperature_min": 15.0,
            "temperature_max": 27.0,
        },
        LAMP: {"name": "Attic lamp", "variant": "lamp", "test": False},
    }
    answer = nodes_answer(nodes, listeners, listed, T0 + 30_000)
    assert [n["name"] for n in answer] == ["Attic lamp", "desk"]
    lamp, desk = answer
    assert desk == {
        "address": DESK,
        "name": "desk",
        "variant": "slot",
        "test": True,
        "temperature_min": 15.0,
        "temperature_max": 27.0,
        "listed": True,
        "last_heard": iso(T0),
        "age_s": 30,
        "quiet": False,
        "firmware": "0.1.0",
        "packet_id": 3,
        "values": {"voltage_v": 4.3},
        "receptions": [{"listener": "neko-0", "rssi": -60, "listener_online": True}],
    }
    assert lamp["last_heard"] is None and lamp["quiet"] and lamp["receptions"] == []


def test_nodes_answer_quiet_and_forgotten():
    nodes = {
        DESK: NodeState(T0, {}, {}),
        LAMP: NodeState(T0 - api.FORGET_S * 1000 - 1000, {}, {}),
    }
    answer = nodes_answer(nodes, {}, {}, T0 + (api.QUIET_S + 1) * 1000)
    assert [n["address"] for n in answer] == [DESK]
    assert answer[0]["quiet"] and not answer[0]["listed"] and answer[0]["name"] is None


def test_backup_state():
    out = "Result=success\nExecMainExitTimestamp=@0\n"

    def run(cmd, **kwargs):
        assert cmd[:3] == ["systemctl", "show", "neko-backup.service"]
        return subprocess.CompletedProcess(cmd, 0, out, "")

    assert backup_state(run) == {
        "finished": "1970-01-01T00:00:00Z",
        "result": "success",
    }
    never = "Result=success\nExecMainExitTimestamp=\n"
    assert (
        backup_state(lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, never, ""))
        is None
    )

    def missing(cmd, **kwargs):
        raise FileNotFoundError("systemctl")

    assert backup_state(missing) is None


# --- Requests -------------------------------------------------------------------


def make_api(tmp_path, nodes_text=None):
    state = State(Clock(T0))
    state.add_reception(reception())
    state.set_listener("neko-0", True)
    nodes_file = tmp_path / "nodes.toml"
    if nodes_text is not None:
        nodes_file.write_text(nodes_text)
    return Api(state, {"me@example.com"}, nodes_file, backup=lambda: None)


def test_handle_auth(tmp_path):
    a = make_api(tmp_path)
    assert a.handle("/api/v1/me", {})[0] == 401
    status, body = a.handle("/api/v1/me", {"Tailscale-User-Login": "eve@example.com"})
    assert status == 403 and "eve@example.com" in body["error"]
    assert a.handle("/api/v1/me", ME) == (
        200,
        {"login": "Me@Example.com", "name": "Me"},
    )


def test_handle_endpoints(tmp_path):
    a = make_api(
        tmp_path,
        f'[[node]]\naddress = "{DESK}"\nname = "desk"\nvariant = "slot"\n'
        "temperature_max = 27\n",
    )
    status, nodes = a.handle("/api/v1/nodes/?x=1", ME)
    assert status == 200 and nodes[0]["name"] == "desk"
    assert (nodes[0]["temperature_min"], nodes[0]["temperature_max"]) == (None, 27.0)
    status, body = a.handle("/api/v1/status", ME)
    assert status == 200
    assert body["listeners"] == [{"id": "neko-0", "online": True, "since": iso(T0)}]
    assert body["backup"] is None
    assert a.handle("/api/v1/nope", ME)[0] == 404


def test_handle_without_node_list(tmp_path):
    status, nodes = make_api(tmp_path).handle("/api/v1/nodes", ME)
    assert status == 200 and nodes[0]["address"] == DESK and not nodes[0]["listed"]


def test_server_round_trip(tmp_path):
    server = api.serve(make_api(tmp_path), "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        request = urllib.request.Request(base + "/api/v1/nodes", headers=ME)
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.headers["Content-Type"] == "application/json"
            assert response.headers["Cache-Control"] == "no-store"
            assert json.loads(response.read())[0]["address"] == DESK
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(base + "/api/v1/nodes", timeout=5)
        assert refused.value.code == 401
    finally:
        server.shutdown()
        server.server_close()


def test_server_survives_an_error(tmp_path):
    a = make_api(tmp_path)
    a.handle = lambda path, headers: 1 / 0
    server = api.serve(a, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/api/v1/me"
    try:
        for _ in range(2):
            with pytest.raises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(url, timeout=5)
            assert error.value.code == 500
    finally:
        server.shutdown()
        server.server_close()


# --- Registering phones for notifications ---------------------------------------

TOKEN = "ab" * 32
CLIENT = {**ME, "X-Neko-Client": "maneki-ios/test"}


def test_register_device(tmp_path):
    from neko.devices import Devices

    a = make_api(tmp_path)
    a.devices = Devices(tmp_path / "devices.json")
    body = json.dumps(
        {"token": TOKEN.upper(), "environment": "sandbox", "name": "Phone"}
    )
    status, answer = a.handle_post("/api/v1/devices", CLIENT, body.encode())
    assert (status, answer) == (200, {"registered": True})
    (device,) = a.devices.all()
    assert device.token == TOKEN  # kept in lower case
    assert (device.environment, device.login, device.name) == (
        "sandbox",
        "Me@Example.com",
        "Phone",
    )


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"[]",
        b"not json",
        json.dumps({"token": "xyz", "environment": "sandbox"}).encode(),
        json.dumps({"token": TOKEN, "environment": "staging"}).encode(),
        json.dumps({"token": TOKEN, "environment": "sandbox", "name": 5}).encode(),
    ],
)
def test_register_device_refuses_bad_bodies(tmp_path, body):
    from neko.devices import Devices

    a = make_api(tmp_path)
    a.devices = Devices(tmp_path / "devices.json")
    status, answer = a.handle_post("/api/v1/devices", CLIENT, body)
    assert status == 400 and answer["error"]
    assert a.devices.all() == []


def test_register_device_needs_login_and_client_header(tmp_path):
    from neko.devices import Devices

    a = make_api(tmp_path)
    a.devices = Devices(tmp_path / "devices.json")
    body = json.dumps({"token": TOKEN, "environment": "sandbox"}).encode()
    assert a.handle_post("/api/v1/devices", {}, body)[0] == 401
    assert a.handle_post("/api/v1/devices", ME, body)[0] == 403
    assert a.devices.all() == []
