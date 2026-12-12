# Hub changelog

Newest first. One section per release tag.

## Unreleased

- `neko-listen --mqtt-host HOST` publishes each report to an MQTT broker,
  with the listener's online/offline status and a last will; topics are in
  `docs/architecture.md`. Reports are queued while the broker is
  unreachable. Adds the first runtime dependency, `paho-mqtt`. Tested on
  a Pi Zero 2 W with Mosquitto 2.0.21: delivery, a broker restart with
  reports queued, and the last will on a killed listener.
- Add the `neko` Python package and the `neko-listen` command: a passive
  BLE scan that decodes Whisker BTHome v2 reports and prints each one once
  as a JSON line. Tested on a Raspberry Pi Zero 2 W (Raspberry Pi OS based
  on Debian 13, Python 3.13) receiving Whisker firmware 0.1.0.
