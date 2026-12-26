# Maneki architecture

Status: plan. Built so far: the Whisker firmware's basic reports, and in
`hub/` the Neko listener, which receives them, and the store, which keeps
them in a database. The rest is not built or
measured yet; items under "Open questions" are unresolved.

## Overview

```
 Whisker nodes            Neko listeners              Main Neko               Phones
 (battery, BLE)           (Pi Zero 2 W, Wi-Fi)        (Pi Zero 2 W)
                                                    +--------------------+
  leak    --BLE adv--+--> listener --MQTT/Wi-Fi-->  | MQTT broker        |
  door    --BLE adv--+                              | dedupe, database   | --API-----> iPhone
  climate --BLE adv------------------------------>  | rules, alerts      | --push----> iPhone
                         (main also listens)        | API                |
                                                    +--------------------+
```

- **Whisker**: battery-powered sensor node. Custom hardware and firmware.
- **Neko**: the hub. Software on Raspberry Pi hardware; no custom board.

## Whisker

### Hardware
- **Module**: nRF52840 Pro Micro style board (USB-C, onboard LiPo charger),
  soldered to a custom carrier PCB.
- **Carrier PCB**: one design for all node types; populate only what each
  unit needs.
  - Leak input: two contacts, one to ground, one to a wake-capable GPIO
    with a 1-10 Mohm external pull-up, ~100 kohm series resistor and a
    small filter capacitor.
  - 2-pin connector in parallel with the leak contacts for a remote probe
    (sensing rope or PCB strip).
  - Second wake-capable input on a 2-pin header (door reed switch).
  - I2C connector (Qwiic / STEMMA QT pinout) plus an interrupt pad, on a
    GPIO-switched supply rail.
  - Footprints: SHT40 temperature/humidity (thermally isolated, at the
    board edge), accelerometer, light sensor, piezo buzzer.
  - Keyed JST-PH battery connector.
- **Battery**: single-cell 3.7 V LiPo, 500-1000 mAh, with a built-in
  protection circuit. The protection is required, not optional: below
  3.38 V the module draws at least 50 uA whatever the firmware does
  (`power.md`), and only the cell's own protection stops a deep discharge.
- **Enclosure**: 3D printed; USB-C access, vent at the humidity sensor,
  stainless screws through the floor as leak contacts.

### Firmware
- Zephyr / nRF Connect SDK, one application with per-variant configuration.
- Sleeps in the lowest-power state; wakes on a sensor input or a timer.
- Sends BLE advertisements in BTHome v2 format (see `protocol.md`).
- **Alarm**: on a leak, advertise rapidly for several minutes, then repeat
  at a slower rate while wet; sound the buzzer.
- **Heartbeat**: battery voltage, status and firmware version about hourly.
- **Battery**: below 3.4 V, switch the chip off (System OFF) to spare the
  cell. USB power or the reset button starts it again.
- **Updates**: wireless, signed images.

### First node types
1. Leak (bathroom cabinet), with sensing rope.
2. Leak plus temperature and humidity.
3. Door / window.
4. Freezer or fridge temperature: the node sits outside the appliance with
   a thermistor on a thin cable through the door seal, so the battery,
   charger and radio stay at room temperature. Built as the thermistor
   variant in `pinout.md`; alarms on a rise above a threshold.
5. BBQ monitor: two high-temperature thermistor probes on the analogue
   inputs, reporting every few seconds while in use. The node sits away
   from the grill at the end of the probe cables.
6. Plant: an I2C capacitive soil moisture probe on the Qwiic connector,
   reporting when a potted plant needs water (`pinout.md`). Needs a
   firmware driver and a moisture object in `protocol.md`; neither exists
   yet.
7. Light: a module wired into a bought motion-activated lamp in place of
   its microcontroller, with no carrier PCB. It runs the lamp and reports
   motion and light level (`light/README.md`).

## Neko

### Roles
| | Main Neko | Satellite listener |
|---|---|---|
| Hardware | Raspberry Pi Zero 2 W, headless (no display) | Raspberry Pi Zero 2 W |
| OS | Raspberry Pi OS Lite, 64-bit | Raspberry Pi OS Lite, 64-bit |
| Runs | Broker, database, rules, alerts, API, and a listener | Listener only |
| Network | Wi-Fi, placed where the signal is strong; a USB Ethernet adapter if Wi-Fi proves unreliable | Wi-Fi |

There is one main Neko. Satellites are added only where Whiskers are out of
its Bluetooth range.

Range is extended by adding satellites, not by BLE long range (coded PHY).
The Raspberry Pi radios do not support it, and it would cost the Whiskers
longer, more power-hungry transmissions. Whiskers stay on ordinary legacy
advertising, which every Bluetooth LE radio can receive.

#### Why Pi Zero 2 W for every Neko
- One kind of hardware and one install everywhere: any spare Zero can
  replace any Neko, the main one included.
- The load is small. Measured on the main Neko with the listener and
  Mosquitto running: 153 MB of 415 MB memory in use (listener 25 MB,
  Mosquitto 8 MB), CPU about 96 % idle. The parts not built yet (storage
  and rules, API, Tailscale) are estimated at 100-150 MB more, which still
  fits. Re-measure as each one is added.
- The Zero's Bluetooth and Wi-Fi share one radio and antenna, so scanning
  and Wi-Fi traffic take turns. This may be why a listener hears fewer
  copies of each report than the Whisker sends; one copy is enough.
- If the main Neko outgrows a Zero, the same install moves to a larger Pi:
  run `hub/deploy/install.sh` there and copy the database across.

### Software
- Python 3, one package (`hub/`) for both roles. Python was chosen for
  speed of development; the load is a few dozen reports a minute.
- The listener scans through a raw HCI socket with the controller's
  duplicate filtering off, which needs the `CAP_NET_RAW` capability (or
  root). BlueZ's D-Bus scanning reports only a node's first advertisement
  in a scan session.
- Each Neko runs the listener as the `neko-listener` systemd service
  (`hub/deploy/`): started at boot, restarted after a crash, as an
  unprivileged throwaway user with only `CAP_NET_RAW`.
- The main Neko also runs the store as the `neko-store` service: it
  subscribes to the reports and writes them to a SQLite database. It
  confirms a report to the broker only after writing it, so the broker
  delivers again whatever a crash interrupted.
- The one runtime dependency is `paho-mqtt`; SQLite comes with Python.
- The broker is Mosquitto, from Debian. On its default settings it accepts
  connections only from the same machine; satellites will need it opened
  to the network with a password, which is not set up yet.

### Data flow
- Each listener scans for Whisker advertisements and publishes each
  report, with received signal strength, to the MQTT broker on the main
  Neko. It drops the repeats within one burst itself.
- The main Neko drops duplicates heard by more than one listener (BTHome
  packet counter), stores, and evaluates rules. The store treats the same
  advertisement from the same node within 30 s as one report.
- Per-listener signal strength is kept to show coverage.

#### MQTT topics

The contract between listeners and the main Neko. Change it in the same
pull request as the code on either side.

| Topic | Payload | QoS | Retained |
|---|---|---|---|
| `maneki/listener/<listener>/status` | `online` or `offline`. `offline` is also the connection's last will, so the broker publishes it if the listener disappears | 1 | Yes |
| `maneki/listener/<listener>/whisker/<address>` | One report as JSON (below) | 1 | No |

`<listener>` is the listener's id, its hostname by default (`neko-0`).
`<address>` is the Whisker's address as `E6:F2:F5:CF:46:18`.

A report carries `time` (UTC, when the listener heard it),
`clock_synced`, `boot_id` and `uptime_s` (below), `address`,
`rssi` (dBm), `listener`, `raw` (the whole advertisement, hex), and one
key per BTHome object decoded, named with its unit: `packet_id`,
`battery_pct`, `temperature_c`, `humidity_pct`, `voltage_v`, `opening`,
`battery_low`, `moisture`, `moving`, `firmware` (`"0.1.0"`). Objects the
node did not send are absent. `unknown_object` names the first object id
the listener could not decode; `trigger_based` is present when set.

```json
{"time": "2026-12-12T02:40:08.900+00:00", "clock_synced": true,
 "boot_id": "553e082a-6532-4232-b29b-37014edf1feb", "uptime_s": 5041.207,
 "address": "E6:F2:F5:CF:46:18",
 "rssi": -35, "packet_id": 8, "temperature_c": 20.5, "voltage_v": 4.37,
 "firmware": "0.1.0", "raw": "0201061016d2fc4000080202080c1211f2000100",
 "listener": "neko-0"}
```

A Pi has no clock battery, so `time` can be hours behind after a start.
`clock_synced` is false until the listener has the time from the network.
`uptime_s`, the seconds since the start, is always right, so the first
report with `clock_synced` true gives the true time of the earlier ones
with the same `boot_id`. An alert must not wait for that.

QoS 1 means a report can arrive twice; a subscriber treats the address
and packet id as the identity of a report. While the broker is
unreachable a listener queues up to 1000 reports in memory and sends them
when it reconnects; they are lost if the listener itself restarts.

### Health monitoring
- A Whisker that misses heartbeats is flagged.
- A satellite that drops off the network is flagged (MQTT last-will).
- An external uptime check should notice if the main Neko itself stops.

### User interface
- The first version of Neko has no display. The user interface is on the
  iPhone.
- Neko exposes an API; the phone interface is a client of it. Nothing in
  Neko depends on a screen being attached.
- Setup and testing use remote login (SSH), or a monitor and keyboard
  plugged in temporarily.
- The phone interface is a native iOS app in SwiftUI, in `app/`, built
  with Xcode on a Mac and installed through an Apple developer account.
  It needs iOS 16, and uses only Apple's libraries.
- The app reaches Neko only through Tailscale, at home and away, so there
  is one address and one sign-in (`app/README.md`).

### Alerts and remote access
- **Notifications**: `neko-alert` sends them through Apple's push service
  straight from the main Neko to the Maneki app, with an APNs key from the
  developer account: no third party and no second app. Chosen over
  Pushover and ntfy on 2026-12-26. The app registers each phone's token
  with `neko-api`. First alerts: per-node temperature limits, a node gone
  quiet, low battery, and Neko's own start (`hub/README.md`, Alerts).
- **Away from home**: Tailscale on the main Neko and the phones; nothing is
  exposed to the internet. Satellites do not need it. The free Personal
  plan allows 6 users and unlimited personal devices
  (tailscale.com/pricing, read 2026-12-24).
- **API**: `neko-api`, on Python's standard HTTP server with no framework,
  to keep the Pi Zero 2 W's memory free (about 30 MB). It listens on
  127.0.0.1 only; `tailscale serve` publishes it over HTTPS and gives the
  caller's Tailscale login, which is the app's sign-in (`hub/README.md`).

### Reliability
- The main Neko keeps its database on an SD card. To keep the card alive:
  - Use a high-endurance card from a known brand.
  - Write the database in batches every few minutes, not once per report.
    Each write costs far more than the bytes in it, because the card
    rewrites whole flash blocks; batching keeps wear negligible.
  - Keep the system log on the card, limited to 50 MB, so an outage
    leaves a record after the power cycle that ends it (decided
    2026-12-26, after a Wi-Fi outage whose log was lost). It adds a few
    MB a day, written every few minutes: far below what wears a card.
  - Back up the database off the Pi, so a failed card costs a re-flash
    and a restore, not the history. `neko-backup` uploads a copy every
    night with rclone, to Google Drive by default (`hub/README.md`).
- Power cuts during a write are a likelier cause of SD card corruption than
  wear. Use a good power supply; a small UPS if outages are common.
- If the main Neko is down no alerts are sent; the buzzer on each leak
  Whisker still sounds.

## Open questions
- Whisker board-level sleep current: measure before PCB layout
  (`power.md`).
- Bootloader and wireless update method on the Pro Micro board.
- Whether Whiskers accept connections, for updates and settings: proposed in
  `downlink.md`, not agreed or built.
- How many satellite listeners the house needs; to be found by walking a
  running Whisker around it.
- Whether Wi-Fi is reliable enough for the main Neko, which every
  satellite depends on as the broker.
- Pull-up value for reliable detection through the sensing rope.
- How the iOS app is distributed to the second phone (TestFlight builds
  expire after 90 days, and an expired build gets no notifications).
- How Neko reports its own faults with no display, beyond the
  notification when it starts, for example a status LED.
