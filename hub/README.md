# Neko

The Maneki hub, in Python. See `docs/architecture.md` for the plan.

Built so far: the **listener**, which scans for Whisker advertisements and
reports each one once: printed as a JSON line, and published to MQTT.
Storage, rules and the API are not built yet.

## Run on the Pi

Needs Python 3.10 or later. Install the MQTT broker, then this package,
from a copy of this folder on the Pi:

```
sudo apt install mosquitto mosquitto-clients
python3 -m venv .venv
.venv/bin/pip install .
sudo .venv/bin/neko-listen --mqtt-host localhost
```

Without `--mqtt-host` the listener only prints. Watch what reaches the
broker with:

```
mosquitto_sub -h localhost -v -t 'maneki/#'
```

Each report is printed as it arrives:

```
{"time": "2026-12-10T03:42:57.982+00:00", "address": "E6:F2:F5:CF:46:18", "rssi": -46,
 "packet_id": 19, "temperature_c": 19.75, "voltage_v": 4.375, "firmware": "0.1.0",
 "raw": "0201061016d2fc40001302b7070c1711f2000100"}
```

The keys are the BTHome objects in `docs/protocol.md`, with their unit in
the name. `rssi` is the first copy of the report heard; `raw` is the whole
advertisement.

Options: `--duration SECONDS` to stop after a while, `--device N` for a
controller other than `hci0`, `--dedupe-window SECONDS` (default 30).

### MQTT

Topics and the report format are in `docs/architecture.md` (MQTT topics).
In short, each report goes to
`maneki/listener/<listener>/whisker/<address>`, and
`maneki/listener/<listener>/status` holds `online` or `offline`
(retained; `offline` is also the last will).

Options: `--mqtt-port` (default 1883), `--listener-id` (default: the
hostname), `--topic-prefix` (default `maneki`).

If the broker goes away the listener keeps scanning, queues reports (up to
1000) and sends them when it reconnects. Mosquitto's default settings
accept connections only from the same machine, which is enough while the
listener and broker share a Pi.

### Bluetooth requirements

- The controller must be on and unblocked:
  `sudo rfkill unblock bluetooth && bluetoothctl power on`. Raspberry Pi OS
  can ship with Bluetooth blocked.
- The listener talks to the controller through a raw HCI socket, so it
  needs root. This is so it can turn off duplicate filtering; BlueZ's
  normal scanning would hide every report after a node's first.
- Nothing else may scan on the same controller while it runs (for example
  `bluetoothctl scan on`); the listener exits with an error if the
  controller refuses its scan settings.

## Develop

```
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
```

The decoding, parsing and MQTT tests run on any platform with no broker
(the MQTT client is replaced by a fake); only the scanner itself needs
Linux.
