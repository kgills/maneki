"""Publish listener reports to the MQTT broker on the main Neko.

Topics (also in docs/architecture.md), under a prefix that defaults to
"maneki":

    <prefix>/listener/<listener>/status            "online" / "offline", retained
    <prefix>/listener/<listener>/whisker/<address> one JSON report per message

"offline" is the connection's last will, so the broker publishes it if the
listener drops off the network without saying goodbye.

Reports use QoS 1. While the broker is unreachable the client keeps
reconnecting and queues reports in memory (up to MAX_QUEUED), sending them
once the connection is back.
"""

from __future__ import annotations

import json
import logging

import paho.mqtt.client as paho

log = logging.getLogger("neko.mqtt")

DEFAULT_PORT = 1883
DEFAULT_PREFIX = "maneki"
KEEPALIVE_S = 60
MAX_QUEUED = 1000  # about 16 hours of one node's reports
RECONNECT_MIN_S = 1
RECONNECT_MAX_S = 60

ONLINE = "online"
OFFLINE = "offline"


def check_topic_level(name: str, what: str) -> str:
    """Refuse names that would change the topic structure."""
    if not name or any(c in name for c in "/+#\0"):
        raise ValueError(f"{what} {name!r} must be non-empty without / + # or NUL")
    return name


class Publisher:
    """One listener's connection to the broker."""

    def __init__(
        self,
        host: str,
        listener_id: str,
        port: int = DEFAULT_PORT,
        prefix: str = DEFAULT_PREFIX,
        client: paho.Client | None = None,
    ):
        self.host = host
        self.port = port
        self.listener_id = check_topic_level(listener_id, "listener id")
        self.prefix = check_topic_level(prefix, "topic prefix")
        base = f"{self.prefix}/listener/{self.listener_id}"
        self.status_topic = f"{base}/status"
        self._report_base = f"{base}/whisker"

        if client is None:
            client = paho.Client(
                paho.CallbackAPIVersion.VERSION2,
                client_id=f"neko-listener-{self.listener_id}",
            )
        self._client = client
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.will_set(self.status_topic, OFFLINE, qos=1, retain=True)
        self._client.reconnect_delay_set(RECONNECT_MIN_S, RECONNECT_MAX_S)
        self._client.max_queued_messages_set(MAX_QUEUED)

    def report_topic(self, address: str) -> str:
        return f"{self._report_base}/{check_topic_level(address, 'address')}"

    def start(self) -> None:
        """Connect in the background; reports queue until connected."""
        log.info("connecting to MQTT broker %s:%d", self.host, self.port)
        self._client.connect_async(self.host, self.port, KEEPALIVE_S)
        self._client.loop_start()

    def stop(self, timeout_s: float = 5.0) -> None:
        """Say "offline", then disconnect."""
        if self._client.is_connected():
            info = self._client.publish(self.status_topic, OFFLINE, qos=1, retain=True)
            try:
                info.wait_for_publish(timeout_s)
            except (RuntimeError, ValueError):
                pass
        self._client.disconnect()
        self._client.loop_stop()

    def publish_report(self, record: dict) -> None:
        payload = json.dumps({**record, "listener": self.listener_id})
        # QoS 1: queued while disconnected, sent at least once.
        info = self._client.publish(
            self.report_topic(record["address"]), payload, qos=1
        )
        if info.rc == paho.MQTT_ERR_QUEUE_SIZE:
            log.warning("MQTT queue full; dropped a report from %s", record["address"])

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.error("MQTT broker refused the connection: %s", reason_code)
            return
        log.info("connected to MQTT broker %s:%d", self.host, self.port)
        client.publish(self.status_topic, ONLINE, qos=1, retain=True)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.warning("lost the MQTT broker (%s); reconnecting", reason_code)
