# Neko

The Maneki hub, in Python. See `docs/architecture.md` for the plan.

Built so far: the **listener**, which scans for Whisker advertisements and
reports each one once: printed as a JSON line, and published to MQTT; and
the **store**, which keeps the published reports in a database on the main
Neko; and the **API**, which the iPhone app reads, reached through
Tailscale; the **alerts**, notifications to the app; and the **watchdog**,
which brings the Pi's Wi-Fi back when it stops working. Rules are not built yet.

## Run on the Pi

Needs Python 3.10 or later and Bluetooth turned on (see below). On the
main Neko, install the MQTT broker, then the listener and the store as
services, from a copy of this folder on the Pi:

```
sudo apt install mosquitto mosquitto-clients
sudo deploy/install.sh --main
```

A satellite needs only the listener: `sudo deploy/install.sh`. Every Neko
also gets the watchdog (below).

`deploy/install.sh` installs the package into a venv in `/opt/neko`, the
systemd services, and their settings in `/etc/default/neko-listener` and
`/etc/default/neko-store` (only the first time; later runs keep your
edits). It then enables and restarts the services, so it also upgrades: run
it again from a newer copy.

The services start at boot, and systemd restarts them 5 s after any crash,
indefinitely. The listener runs as a throwaway user (`DynamicUser`) with one
capability, `CAP_NET_RAW`, which raw Bluetooth sockets need; not as root.

```
systemctl status neko-listener              # running?
journalctl -u neko-listener -f              # its log, and every report
sudo systemctl restart neko-listener        # after editing the settings
```

Watch what reaches the broker with:

```
mosquitto_sub -h localhost -v -t 'maneki/#'
```

To run it by hand instead (stop the service first: only one scanner may
use the controller), with or without `--mqtt-host`:

```
python3 -m venv .venv && .venv/bin/pip install .
sudo .venv/bin/neko-listen --mqtt-host localhost
```

Each report is printed as it arrives:

```
{"time": "2026-12-10T03:42:57.982+00:00", "clock_synced": true,
 "boot_id": "553e082a-6532-4232-b29b-37014edf1feb", "uptime_s": 5041.207,
 "address": "E6:F2:F5:CF:46:18", "rssi": -46,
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

### Stored reports

The `neko-store` service writes every report to the SQLite database
`/var/lib/neko/neko.db`, as the system user `neko`. Reports are written in
batches, after at most 5 minutes (`--flush-seconds`) or 20 reports, to
spare the SD card, so the newest ones are not there yet. To look at them
(`install.sh --main` installs `sqlite3`):

```
sudo -u neko sqlite3 -box /var/lib/neko/neko.db "
  SELECT datetime(time_ms / 1000, 'unixepoch', 'localtime') AS time,
         address, packet_id, temperature_c, voltage_v, listener, rssi
  FROM report JOIN reception ON report_id = report.id
  ORDER BY time_ms DESC LIMIT 20"
```

| Table | One row per | Columns |
|---|---|---|
| `report` | Report a Whisker sent | `time_ms` (UTC, when it was heard), `address`, one column per BTHome object named as in MQTT, `raw` |
| `reception` | Listener that heard it | `report_id`, `listener`, `rssi` |
| `uncertain_time` | Report whose time may be wrong (below) | `report_id`, `listener`, `boot_id`, `uptime_ms` |

- If the store stops or crashes, the broker keeps its reports (Mosquitto:
  up to 1000) and delivers them when it is back.
- A power cut loses the reports not written yet, normally the last 5
  minutes.
- A report takes about 150 bytes. One node reporting every minute adds
  about 80 MB a year. Nothing is deleted automatically.
- The Pi has no clock battery, so after a start its clock is behind until
  it gets the time from the network. Reports heard before that are stored
  at once and listed in the table `uncertain_time`. When the listener's
  clock is set, the store corrects their times and removes them from it.
  They stay listed, with a wrong time, if the Pi stops before its clock was
  ever set. This relies on `systemd-timesyncd`, which Raspberry Pi OS uses.
- To copy the database while the store runs, use `.backup` in `sqlite3`,
  not `cp`.
- When a new version of the store upgrades the database, it first keeps a
  copy next to it, `/var/lib/neko/neko.db.v<old version>-<UTC time>`.
  These are not deleted automatically.

### Backup

On the main Neko, the `neko-backup.timer` runs `neko-backup` every night at
03:30 (up to 30 minutes later; at the next start if the Pi was off). It
copies the database safely while the store runs, checks and compresses the
copy, and uploads it with [rclone](https://rclone.org) as
`neko-<UTC time>.db.gz`. It then deletes old copies on the remote, keeping
the newest 30 (`--keep`) and the first copy of every month. It never
deletes a file whose name it did not make, and deletes nothing if the
upload failed. A failed backup shows in `systemctl --failed`; its messages
are in `journalctl -u neko-backup`.

The remote is set in `/etc/default/neko-backup`; by default the folder
`maneki-backup` on the rclone remote `gdrive`. The backups are not
encrypted: anyone with access to that Google account can read the sensor
history.

**Setting it up**, once:

1. In the Google Cloud console, make an OAuth client of type "Desktop
   app" in a project with the Google Drive API enabled, and publish the
   app (in "Testing", Google ends its access after a week). rclone's
   [Drive instructions](https://rclone.org/drive/#making-your-own-client-id)
   cover this.
2. `sudo apt install rclone` on the Pi.
3. On a computer with a browser, run `rclone config` and make a remote
   named `gdrive`: storage `drive`, your client id and secret, scope
   `drive.file` (rclone can then reach only the files it made). Sign in when
   the browser opens.
4. Copy that remote's settings to the Pi as `/var/lib/neko/rclone.conf`,
   readable only by `neko`, and remove them from the computer:
   ```
   sudo install -o neko -g neko -m 600 rclone.conf /var/lib/neko/rclone.conf
   ```
   The file holds the sign-in. Never commit it or paste it anywhere.
5. Run a backup now, and check it:
   ```
   sudo systemctl start neko-backup
   journalctl -u neko-backup -n 5
   ```

Do not run rclone with that file as root: when rclone renews the
sign-in it rewrites the file, which would then belong to root, and the
backups would fail.

**Restoring**, on a Pi with Neko installed (`--main`), for example after
the SD card failed. Reports that came in after the copy are lost, except
those the broker still holds for the store.

Download the copy you want from the `maneki-backup` folder on Google
Drive (in a browser, or with rclone on your computer) and copy it to the
Pi. Then, on the Pi:

```
gunzip neko-<time>.db.gz
mv neko-<time>.db neko.db
sqlite3 neko.db "PRAGMA integrity_check"      # must print: ok
sudo systemctl stop neko-store
sudo rm -f /var/lib/neko/neko.db-wal /var/lib/neko/neko.db-shm
sudo install -o neko -g neko -m 640 neko.db /var/lib/neko/neko.db
sudo systemctl start neko-store
```

Remove the old `-wal` and `-shm` files as shown: left in place, they
would be applied to the restored database and damage it. On a new card,
set up the backup again from step 2; the Google client stays the same.

### Network watchdog

A Pi Zero 2 W shares one radio chip between Wi-Fi and Bluetooth, and its
Wi-Fi has stopped passing traffic while everything else ran on: the
listener and store kept working, but there was no app and no SSH until
the Pi was power cycled. `neko-watchdog` fixes that without anyone at
home. `install.sh` installs it on every Neko.

Every minute it pings the router (the default route's gateway, or
`--target`). After 3 failed checks in a row it turns Wi-Fi off and on with
`nmcli`, and again after every 3 more. After 10 it reboots the Pi, but
never in the first 15 minutes after boot, at most once an hour, and not
while `neko-update` runs, so an update is not cut short. A router that is
off for hours therefore costs at most one reboot an hour. The time of its
last reboot is in `/var/lib/neko-watchdog`. Change the limits, or turn
reboots off with `--no-reboot`, in `/etc/default/neko-watchdog`.

```
journalctl -u neko-watchdog          # failed checks and what it did
```

Raspberry Pi OS keeps the system log in memory only, so a reboot or power
cycle loses the record of what went wrong. To keep it on the SD card,
limited to 50 MB:

```
sudo mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nSystemMaxUse=50M\n' |
  sudo tee /etc/systemd/journald.conf.d/90-persistent.conf
sudo systemctl restart systemd-journald
journalctl --list-boots              # earlier boots are kept from now on
```

Wi-Fi power saving on this chip also drops packets; turn it off for the
Wi-Fi connection (it stays off across reboots):

```
nmcli -t -f NAME,DEVICE connection show --active   # the wlan0 connection
sudo nmcli connection modify <name> 802-11-wireless.powersave 2
```

### API and Tailscale

`neko-api` serves the main Neko's state to the iPhone app as JSON. It
listens on `127.0.0.1:8080` only. Tailscale publishes it over HTTPS to
your own devices, at home or away, and tells it who is asking; nothing is
exposed to the internet. `install.sh --main` installs it as the
`neko-api` service.

1. Install Tailscale on the Pi and log it in to your account (it prints a
   link to open in a browser):

   ```
   curl -fsSL https://tailscale.com/install.sh | sh
   sudo tailscale up
   ```

2. Publish the API in your tailnet, over HTTPS with a certificate
   Tailscale provides. It stays across restarts:

   ```
   sudo tailscale serve --bg 8080
   tailscale serve status         # shows the address, https://<pi>.<tailnet>.ts.net
   ```

3. Allow your Tailscale login (the email address you log in with) in
   `/etc/default/neko-api`, then `sudo systemctl restart neko-api`:

   ```
   NEKO_API_ARGS="--mqtt-host localhost --allow-user you@example.com"
   ```

4. Install Tailscale on the iPhone and log in to the same account.

Check it from another device in the tailnet:
`curl https://<pi>.<tailnet>.ts.net/api/v1/me`.

Tailscale adds the `Tailscale-User-Login` header to each request it
passes on, and removes it from requests that already carry one. The API
answers only logins given with `--allow-user`: 401 without the header, 403
for others. Requests from devices tagged in Tailscale carry no login and
are refused. Any program on the Pi itself could send the header to
127.0.0.1, so run nothing untrusted on the main Neko.

Endpoints, all JSON. Times are UTC, as `2026-12-24T22:18:01Z`.

| Endpoint | Answer |
|---|---|
| `GET /api/v1/me` | `login` and `name` of the caller |
| `GET /api/v1/status` | `neko` (version, when the API started), `listeners` (`id`, `online`, `since`: when the API saw it change, `null` if it has not), `backup` (`finished`, `result` of the last nightly backup, or `null`) |
| `GET /api/v1/nodes` | Every node heard in the last 30 days or listed in `/etc/neko/nodes.toml`: `address`, `name`, `variant`, `test`, `temperature_min` and `temperature_max` (its limits for alerts, `null` if none), `listed`, `last_heard`, `age_s`, `quiet` (no report for over 3 minutes, or never heard), `firmware`, `packet_id`, `values` (the decoded report, as in MQTT), `receptions` (`listener`, `rssi`, `listener_online`) |

| `GET /api/v1/firmware` | `releases` (the last 10 firmware releases: `tag`, `prerelease`, `published`, `url`, `notes`), `newest` (what `neko-update rollout` would do with the newest: `tag`, `prerelease`, and per listed node `action` (`send`; `current` if it already reports the release's version; `skip`), `reason`, `running`, the firmware it reports), `rollout` (as below), `error` (if GitHub could not be read) |
| `GET /api/v1/rollout` | The current or last rollout, or `null`: `tag`, `prerelease`, `requested_by`, `state` (`requested`, `running`, `done`, `failed`, or `interrupted` if it stopped without saying how it ended), `started`, `finished`, `error`, and per node `state` (`waiting`, `working`, `updated`, `already`, `skipped`, `failed`) and `detail` |
| `POST /api/v1/rollout` | Start a rollout: body `{"tag": "fw-vX.Y.Z"}`, header `X-Neko-Client` (any value). 202 when asked for, 409 if one is under way, 404 for no such release |
| `POST /api/v1/devices` | Register the phone for notifications (Alerts, below): body `{"token": "<APNs device token, hex>", "environment": "production"` (TestFlight, App Store) `or "sandbox"` (built from Xcode)`, "name": "<the phone's name>"}`, header `X-Neko-Client`. 200 `{"registered": true}`; 400 for a bad body. Registering the same token again refreshes it |

Reports and listener status come live from MQTT. At start, each node's
last report comes from the database, which can be up to five minutes
behind (Stored reports, above). Releases are read from GitHub at most
every 10 minutes.

A rollout from the API is the same as `sudo neko-update rollout <tag>`
(below): pre-releases go to test nodes only. The API runs unprivileged and
cannot run it itself. It writes the request to
`/var/lib/neko/rollout/request.json`; the `neko-rollout.path` unit sees
the file and starts `neko-rollout.service` as root, which checks the
request, removes it, runs the rollout and writes its progress to
`status.json` beside it. Its output is in
`journalctl -u neko-rollout`.

A `POST` must carry the `X-Neko-Client` header. Tailscale vouches for the
device, not the program on it, so without that rule a web page open on
the phone could post to the API. A browser sends a custom header to
another site only if the site allows it, which this API never does.

### Alerts

`neko-alert` sends notifications to the Maneki app on the phones that
registered with `neko-api`, through Apple's push service. For each node in
`/etc/neko/nodes.toml` it notifies when:

- the temperature goes above `temperature_max` or below `temperature_min`
  (per node, in °C, both optional; example under Rolling out a release),
  and once when it is back inside by 1 °C (`--margin`), so a reading that
  hovers at a limit notifies only once;
- the node has sent no report for 15 minutes (`--quiet-after`), and when it
  is heard again;
- the node first reports `battery_low`;

and once per boot when Neko itself has just started, saying if the
watchdog rebooted it. Nodes not in the list are ignored. Edits to the list
take effect within a minute, with no restart. What has been notified is
kept in `/var/lib/neko/alert-state.json`, so a restart does not repeat it.
A report queued by a listener that lost the broker, more than 10 minutes
old when it arrives, shows the node is alive but notifies nothing else.

`install.sh --main` installs it. Until the APNs key is set up it only
writes the notifications to its log:

```
journalctl -u neko-alert -f
```

Set up the key once:

1. In the Apple developer account, Certificates, IDs & Profiles: under
   Identifiers, open the app's ID (`com.kgills.maneki`) and tick Push
   Notifications. Under Keys, add a key with Apple Push Notifications
   service (APNs) ticked, download its `.p8` (only once) and note its
   Key ID. Your Team ID is under Membership details.
2. Copy the key to the Pi, readable by `neko-alert` and no one else, from
   the computer it was downloaded to:

   ```
   scp AuthKey_ABC123DEFG.p8 neko-0.local:
   ssh neko-0.local 'sudo install -o root -g neko -m 640 AuthKey_ABC123DEFG.p8 /etc/neko/apns.p8 && rm AuthKey_ABC123DEFG.p8'
   ```

3. Add `--apns-key-id` and `--apns-team-id` to `NEKO_ALERT_ARGS` in
   `/etc/default/neko-alert`, then `sudo systemctl restart neko-alert`.
4. Open the app on each phone and allow notifications; it registers itself
   with Neko (`/var/lib/neko/devices.json`). Then send a test:

   ```
   sudo -u neko /opt/neko/venv/bin/neko-alert test $(sed -n 's/^NEKO_ALERT_ARGS="\(.*\)"/\1/p' /etc/default/neko-alert)
   ```

   It prints, for each phone, `sent` or Apple's reason for refusing.

Apple's service needs HTTP/2 and a signed token; Python's standard library
has neither, so `neko-alert` uses `curl` (with HTTP/2) and `openssl`, both
part of Raspberry Pi OS, instead of adding packages to the Pi Zero's
memory. The key and the token are never logged, and the token goes to
`curl` on its standard input, not its command line. A phone whose token
Apple refuses as no longer valid is forgotten; it registers again the next
time the app opens. TestFlight builds expire after 90 days, and an expired
app gets no notifications until a new build is installed.

If the main Neko itself is down, no alerts are sent.

### Pairing and firmware updates

`neko-update` pairs with a Whisker and sends it new firmware, in the
node's connection slots (`docs/downlink.md`). It needs firmware built with
`slot.conf`, and runs as root on the Pi whose controller hears the node,
with the listener and the MQTT broker running: it times the slots from
the node's reports. For each connection it stops the listener and starts
it again, so other nodes' reports are missed for about a minute.

Pair once, with the node plugged by USB into a computer that can reach
Neko over SSH (Neko itself works too). The node gives one-use pairing
data on its USB serial port, and the script passes it to Neko on stdin:

```
scripts/pair-whisker.sh /dev/ttyACM0 neko-0.local
```

Then, on Neko, list a node's images or send it an update. `send` takes
the `zephyr.signed.bin` from CI's build (signed with the Whisker key),
waits for the next slot to check that the new image runs and confirmed
itself, and does nothing if the node already runs it:

```
sudo /opt/neko/venv/bin/neko-update info E6:F2:F5:CF:46:18
sudo /opt/neko/venv/bin/neko-update send E6:F2:F5:CF:46:18 zephyr.signed.bin
```

Each command takes up to about 5 minutes per slot it uses: one for
`info` and `pair`, two for `send`. A failed connection is tried again in
the next slot (`--tries`). The lamp variant has a slot in every report:
add `--every 1`, here and after `pair-whisker.sh`'s host.

#### Rolling out a release

`neko-update rollout` sends a firmware release from GitHub
(`docs/releasing.md`) to the nodes in Neko's node list,
`/etc/neko/nodes.toml` (`--nodes`), each node its own variant's image:

```
[[node]]
address = "E6:F2:F5:CF:46:18"
name = "desk"           # optional
variant = "slot"        # slot or lamp, as in the release
test = true             # gets pre-releases; keep its USB port in reach
temperature_min = 15    # optional: notify below 15 °C (Alerts, above)
temperature_max = 27    # and above 27 °C

[[node]]
address = "C0:11:22:33:44:55"
name = "living room lamp"
variant = "lamp"
```

```
sudo /opt/neko/venv/bin/neko-update rollout --dry-run   # what it would do
sudo /opt/neko/venv/bin/neko-update rollout             # the newest release
sudo /opt/neko/venv/bin/neko-update rollout fw-v0.2.0   # a given one
```

- A pre-release goes only to test nodes; a release to every node.
- Test nodes go first, then the rest, one at a time. Each takes two slots
  (send, then check that the image runs and confirmed itself), so about
  ten minutes; a node already running the image takes one.
- It stops at the first node that fails, so a bad release goes no further.
- It refuses to put an older version on a node (`--allow-downgrade`).
- `plain` nodes have no slot and are skipped: update them over USB.
- It checks each download against GitHub's digest and each image against
  the release's manifest; MCUboot on the node checks the signature.
  `--dry-run` needs no root.

### Bluetooth requirements

- The controller must be on and unblocked:
  `sudo rfkill unblock bluetooth && bluetoothctl power on`. Raspberry Pi OS
  can ship with Bluetooth blocked. Both settings survive a reboot.
- The listener talks to the controller through a raw HCI socket, so it
  needs root or `CAP_NET_RAW`. This is so it can turn off duplicate
  filtering; BlueZ's
  normal scanning would hide every report after a node's first.
- Nothing else may scan on the same controller while it runs (for example
  `bluetoothctl scan on`); the listener exits with an error if the
  controller refuses its scan settings. `neko-update` stops it while
  connected.

## Develop

```
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
```

The decoding, parsing, MQTT and store tests run on any platform with no broker
(the MQTT client is replaced by a fake); only the scanner itself needs
Linux.
