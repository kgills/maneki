# Neko

The Maneki hub, in Python. See `docs/architecture.md` for the plan.

Built so far: the **listener**, which scans for Whisker advertisements and
prints each report once, as a JSON line. MQTT, storage, rules and the API
are not built yet.

## Run on the Pi

Needs Python 3.10 or later; no other packages. From a copy of this folder
on the Pi:

```
python3 -m venv .venv
.venv/bin/pip install .
sudo .venv/bin/neko-listen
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

The decoding and parsing tests run on any platform; only the scanner
itself needs Linux.
