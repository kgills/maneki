import pytest

from neko.alert import Alerter, Message, Notifier, startup_message
from neko.apns import ApnsError, Result
from neko.devices import Device, Devices
from neko.rollout import Node

DESK = "E6:F2:F5:CF:46:18"
LAMP = "C0:11:22:33:44:55"
NOW = 1_800_000_000.0

DESK_NODE = Node(DESK, "slot", "desk", True, temperature_min=15, temperature_max=27)


def alerter(nodes=(DESK_NODE,), saved=None):
    return Alerter(list(nodes), NOW, quiet_after_s=15 * 60, margin_c=1.0, saved=saved)


def feed(a, temperatures, address=DESK, start=NOW):
    """Titles notified for a run of reports, one a minute."""
    titles = []
    for i, t in enumerate(temperatures):
        now = start + 60 * i
        titles += [
            m.title
            for m in a.report(address, int(now * 1000), {"temperature_c": t}, now)
        ]
    return titles


def test_inside_limits_is_quiet():
    assert feed(alerter(), [20, 26.9, 27, 15, 21]) == []


def test_too_warm_then_back_with_margin():
    a = alerter()
    assert feed(a, [26, 27.4, 28, 26.5, 26.1]) == ["desk is too warm"]
    assert feed(a, [26.0]) == ["desk is back to normal"]
    assert a.alerts[DESK].temperature == "ok"


def test_too_cold_then_back():
    a = alerter()
    assert feed(a, [14.9, 15.5, 16]) == ["desk is too cold", "desk is back to normal"]


def test_hovering_at_a_limit_notifies_once():
    a = alerter()
    assert feed(a, [27.1, 26.8, 27.2, 26.5, 27.3, 26.9]) == ["desk is too warm"]


def test_message_text():
    a = alerter()
    (warm,) = a.report(DESK, int(NOW * 1000), {"temperature_c": 27.45}, NOW)
    assert warm == Message(
        "desk is too warm", "27.4 °C, above its limit of 27 °C.", DESK
    )


def test_node_without_limits_or_unlisted():
    plain = Node(LAMP, "lamp", "lamp")
    a = alerter([plain])
    assert feed(a, [50, -10], address=LAMP) == []
    assert feed(a, [50], address=DESK) == []  # not listed


def test_stale_report_counts_as_heard_but_not_news():
    a = alerter()
    old_ms = int((NOW - 3600) * 1000)
    assert a.report(DESK, old_ms, {"temperature_c": 40, "battery_low": 1}, NOW) == []
    assert a.alerts[DESK].temperature == "ok"


def test_battery_low_once():
    a = alerter()

    def battery(flag, now):
        return [
            m.title for m in a.report(DESK, int(now * 1000), {"battery_low": flag}, now)
        ]

    assert battery(1, NOW) == ["desk: battery low"]
    assert battery(1, NOW + 60) == []
    assert battery(0, NOW + 120) == []
    assert battery(1, NOW + 180) == ["desk: battery low"]


def test_quiet_and_back():
    a = alerter()
    assert a.tick(NOW + 14 * 60) == []
    (quiet,) = a.tick(NOW + 16 * 60)
    assert quiet == Message("desk has gone quiet", "No report for 16 min.", DESK)
    assert a.tick(NOW + 30 * 60) == []  # once
    later = NOW + 42 * 60
    (back,) = a.report(DESK, int(later * 1000), {}, later)
    assert back.title == "desk is reporting again"
    assert back.body == "It was quiet for 42 min."
    assert a.tick(later + 60) == []


def test_restart_keeps_what_was_notified():
    a = alerter()
    feed(a, [30])
    a.tick(NOW + 20 * 60)
    saved = a.saved()
    assert saved[DESK]["temperature"] == "high" and saved[DESK]["quiet"]

    restarted = alerter(saved=saved)
    later = NOW + 3600
    titles = [
        m.title
        for m in restarted.report(DESK, int(later * 1000), {"temperature_c": 30}, later)
    ]
    # Back from quiet, but not "too warm" again.
    assert titles == ["desk is reporting again"]


def test_node_list_changes():
    a = alerter()
    feed(a, [30])
    lamp = Node(LAMP, "lamp", "lamp", temperature_max=20)
    a.set_nodes([lamp], NOW + 60)
    assert DESK not in a.alerts
    assert feed(a, [21], address=LAMP, start=NOW + 120) == ["lamp is too warm"]
    # A new node gets the full wait before it counts as quiet.
    assert a.tick(NOW + 60 + 14 * 60) == []


def test_startup_message():
    assert startup_message(20 * 60, NOW, None) is None  # only the service restarted
    assert startup_message(120, NOW, None).title == "Neko started"
    watchdog = startup_message(120, NOW, NOW - 120 - 30)
    assert watchdog.title == "Neko restarted" and "watchdog" in watchdog.body
    # A watchdog reboot long before this boot is not the reason.
    assert startup_message(120, NOW, NOW - 86400).title == "Neko started"


class FakeClient:
    def __init__(self, results):
        self.results = results
        self.sent = []

    def send(self, token, environment, payload):
        self.sent.append((token, environment, payload))
        result = self.results[token]
        if isinstance(result, Exception):
            raise result
        return result


def test_notifier_sends_to_every_phone_and_forgets_gone_ones(tmp_path):
    devices = Devices(tmp_path / "devices.json")
    for token, name in [("aa" * 32, "Mine"), ("bb" * 32, "Old"), ("cc" * 32, "Flaky")]:
        devices.register(Device(token, "production", "me@example.com", name, "t"))
    client = FakeClient(
        {
            "aa" * 32: Result(200),
            "bb" * 32: Result(410, "Unregistered"),
            "cc" * 32: ApnsError("curl: timeout"),
        }
    )
    outcomes = Notifier(client, devices).send(
        Message("desk is too warm", "28 °C.", DESK)
    )
    assert outcomes == [
        ("Mine", "sent"),
        ("Old", "refused: 410 Unregistered"),
        ("Flaky", "error: curl: timeout"),
    ]
    assert [d.name for d in devices.all()] == ["Mine", "Flaky"]
    payload = client.sent[0][2]
    assert payload["aps"]["alert"] == {"title": "desk is too warm", "body": "28 °C."}
    assert payload["aps"]["thread-id"] == DESK and payload["address"] == DESK


@pytest.mark.parametrize("client", [None, FakeClient({})])
def test_notifier_without_key_or_phones_only_logs(tmp_path, client):
    devices = Devices(tmp_path / "devices.json")
    assert Notifier(client, devices).send(Message("t", "b")) == []
