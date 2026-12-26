# Hub changelog

Newest first. One section per release tag.

## Unreleased

- `GET /api/v1/nodes`: `temperature_min` and `temperature_max`, each
  node's limits for alerts, `null` if none.
- `neko-alert`, on the main Neko: notifications to the iPhone app through
  Apple's push service, for a node above `temperature_max` or below
  `temperature_min` (new, optional, per node in `/etc/neko/nodes.toml`)
  and back inside, a node quiet for 15 minutes and heard again,
  `battery_low`, and Neko's own start (saying if the watchdog rebooted
  it). `neko-alert test` sends a test. Uses `curl` and `openssl`, no new
  Python packages. Only logs until the APNs key is set up (README,
  Alerts). `install.sh --main` installs it.
- `neko-api`: `POST /api/v1/devices`, where the app registers its push
  token.
- `neko-watchdog`, on every Neko: pings the router every minute; after 3
  failed checks turns Wi-Fi off and on, after 10 reboots the Pi (not in
  the first 15 minutes after boot, at most once an hour, not while
  `neko-update` runs). `install.sh` installs and starts it. The README
  also shows how to keep the system log across reboots and turn off
  Wi-Fi power saving.
- `GET /api/v1/firmware`: a node that already reports the newest
  release's version is `current`, not `send`, and one that reports a
  newer version is `skip`, so the app no longer offers to send them.

- `neko-api` firmware endpoints: `GET /api/v1/firmware` (releases, and
  what the newest would do to each node), `GET /api/v1/rollout` (progress)
  and `POST /api/v1/rollout` (start one). The request goes to a root
  service, `neko-rollout`, started by a path unit; `install.sh --main`
  installs both. `neko-update rollout` gains `--request` and
  `--status-file`.
- `neko-api`, on the main Neko: JSON for the iPhone app (`/api/v1/me`,
  `/status`, `/nodes`), on 127.0.0.1, published to your devices with
  `tailscale serve`. Answers only Tailscale logins given with
  `--allow-user`. `install.sh --main` installs and starts it.
- `neko-update rollout`: send a firmware release from GitHub to the nodes
  in `/etc/neko/nodes.toml`, each its own variant. Pre-releases go only to
  nodes marked `test`. One node at a time, test nodes first; stops at the
  first failure. `send` and `rollout` refuse to put an older version on a
  node unless `--allow-downgrade` is given.
- `neko-update`: pair with a Whisker (`pair`, with
  `scripts/pair-whisker.sh`), list its firmware images (`info`) and send
  it an update (`send`), in its connection slots. Needs firmware with
  `slot.conf`. Stops the listener for each connection. Adds `smpclient`
  (with `bleak`) to the dependencies.
- `install.sh --main` installs `sqlite3`, which the README's steps for
  looking at the database and restoring a backup use. The test Pi's
  Raspberry Pi OS image did not include it.
- `neko-listen --active` scans actively, so the listener sends scan
  requests. Needed for Whisker transmit power control (`docs/downlink.md`);
  the default is still a passive scan. Reports from nodes that use it gain
  `tx_power_dbm`, and from some test builds `heard_rssi_dbm`. Run on a
  Raspberry Pi Zero 2 W.
- `neko-backup`, run every night on the main Neko by `neko-backup.timer`,
  uploads a checked, compressed copy of the database with rclone (by
  default to Google Drive) and keeps the newest 30 and one a month. Set up
  and restore as in `hub/README.md`. The store now also keeps a copy of the
  database before it upgrades it.
- `neko.slot_probe`: prototype tool that measures how often a Pi can connect
  to a Whisker in its connection slot, and with `--transfer` how fast it can
  send data (`docs/downlink.md`).
- Reports heard after a start, before the Pi has the time from the network,
  no longer keep a wrong time: each report now also carries `clock_synced`,
  `boot_id` and `uptime_s`, and the store corrects the early ones once the
  clock is set. An existing database is upgraded when the store starts.
- `neko-store`, a new service for the main Neko, keeps every report in a
  SQLite database (`/var/lib/neko/neko.db`), once per report with the
  signal strength at each listener. Install it with
  `hub/deploy/install.sh --main`. Tested on a Pi Zero 2 W with Mosquitto:
  batches, a killed store, reports sent while it was down, and duplicates.
- Run the listener as the `neko-listener` systemd service, installed and
  upgraded with `hub/deploy/install.sh`: starts at boot, restarts 5 s
  after a crash, runs unprivileged with only `CAP_NET_RAW`, and takes its
  options from `/etc/default/neko-listener`.
- On SIGTERM (how systemd stops a service) the listener now stops cleanly
  like Ctrl-C: the scan is switched off and MQTT gets "offline". The
  report count logged at a stop was always 0; it is now correct.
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
