import json
from types import SimpleNamespace

import paho.mqtt.client as paho
import pytest

from neko.mqtt import OFFLINE, ONLINE, Publisher


class FakeClient:
    """Records what the Publisher asks of a paho client."""

    def __init__(self, queue_full=False):
        self.calls = []
        self.published = []
        self.connected = False
        self.queue_full = queue_full

    def will_set(self, topic, payload, qos, retain):
        self.will = (topic, payload, qos, retain)

    def reconnect_delay_set(self, min_delay, max_delay):
        pass

    def max_queued_messages_set(self, n):
        self.max_queued = n

    def connect_async(self, host, port, keepalive):
        self.calls.append(("connect_async", host, port))

    def loop_start(self):
        self.calls.append(("loop_start",))

    def loop_stop(self):
        self.calls.append(("loop_stop",))

    def disconnect(self):
        self.calls.append(("disconnect",))

    def is_connected(self):
        return self.connected

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, payload, qos, retain))
        rc = paho.MQTT_ERR_QUEUE_SIZE if self.queue_full else paho.MQTT_ERR_SUCCESS
        return SimpleNamespace(rc=rc, wait_for_publish=lambda timeout: None)


RECORD = {"address": "E6:F2:F5:CF:46:18", "rssi": -40, "packet_id": 3}


def make(**kwargs):
    client = FakeClient(**kwargs)
    return Publisher("localhost", "neko-0", client=client), client


def test_last_will_is_retained_offline():
    pub, client = make()
    assert pub.status_topic == "maneki/listener/neko-0/status"
    assert client.will == ("maneki/listener/neko-0/status", OFFLINE, 1, True)
    assert client.max_queued > 0


def test_online_on_connect():
    pub, client = make()
    ok = SimpleNamespace(is_failure=False)
    pub._on_connect(client, None, None, ok, None)
    assert client.published == [("maneki/listener/neko-0/status", ONLINE, 1, True)]


def test_refused_connection_does_not_say_online():
    pub, client = make()
    refused = SimpleNamespace(is_failure=True)
    pub._on_connect(client, None, None, refused, None)
    assert client.published == []


def test_report_topic_and_payload():
    pub, client = make()
    pub.publish_report(RECORD)
    ((topic, payload, qos, retain),) = client.published
    assert topic == "maneki/listener/neko-0/whisker/E6:F2:F5:CF:46:18"
    assert json.loads(payload) == {**RECORD, "listener": "neko-0"}
    assert (qos, retain) == (1, False)


def test_queue_full_is_logged(caplog):
    pub, _ = make(queue_full=True)
    pub.publish_report(RECORD)
    assert "queue full" in caplog.text


def test_start_and_stop():
    pub, client = make()
    pub.start()
    client.connected = True
    pub.stop()
    assert client.calls == [
        ("connect_async", "localhost", 1883),
        ("loop_start",),
        ("disconnect",),
        ("loop_stop",),
    ]
    assert client.published[-1] == ("maneki/listener/neko-0/status", OFFLINE, 1, True)


def test_stop_when_never_connected_does_not_publish():
    pub, client = make()
    pub.stop()
    assert client.published == []


@pytest.mark.parametrize("bad", ["", "a/b", "a+b", "a#", "x\0"])
def test_topic_levels_are_checked(bad):
    with pytest.raises(ValueError):
        Publisher("localhost", bad, client=FakeClient())
    with pytest.raises(ValueError):
        Publisher("localhost", "neko-0", prefix=bad, client=FakeClient())
