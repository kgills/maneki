# Maneki architecture

Status: plan. Built so far: the Whisker firmware's basic reports and the
Neko listener (`hub/`), which receives them. The rest is not built or
measured yet; items under "Open questions" are unresolved.

## Overview

```
 Whisker nodes            Neko listeners              Main Neko               Phones
 (battery, BLE)           (Pi Zero 2 W, Wi-Fi)        (Pi, no display)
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

## Neko

### Roles
| | Main Neko | Satellite listener |
|---|---|---|
| Hardware | Raspberry Pi, headless (no display) | Raspberry Pi Zero 2 W |
| Runs | Broker, database, rules, alerts, API, and a listener | Listener only |
| Network | Ethernet preferred | Wi-Fi |

There is one main Neko. Satellites are added only where Whiskers are out of
its Bluetooth range.

For now the main Neko also runs on a Raspberry Pi Zero 2 W. Moving it to a
larger Pi with an SSD (see Reliability) is deferred until the database and
the other main-Neko roles exist.

### Software
- Python 3, one package (`hub/`) for both roles. Python was chosen for
  speed of development; the load is a few dozen reports a minute.
- The listener scans through a raw HCI socket with the controller's
  duplicate filtering off, so it runs as root. BlueZ's D-Bus scanning
  reports only a node's first advertisement in a scan session.
- The listener has no runtime dependencies beyond the standard library.

Range is extended by adding satellites, not by BLE long range (coded PHY).
The Raspberry Pi radios do not support it, and it would cost the Whiskers
longer, more power-hungry transmissions. Whiskers stay on ordinary legacy
advertising, which every Bluetooth LE radio can receive.

### Data flow
- Each listener scans for Whisker advertisements and publishes them raw,
  with received signal strength, to the MQTT broker on the main Neko.
- The main Neko drops duplicates heard by more than one listener (BTHome
  packet counter), decodes, stores, and evaluates rules.
- Per-listener signal strength is kept to show coverage.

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
- The phone interface is a native iOS app, built with Xcode on a Mac and
  installed through an Apple developer account. Its source will live in
  its own top-level folder in this repository.
- The app reaches Neko over the home network, and over Tailscale when away.

### Alerts and remote access
- **Notifications**: Pushover or ntfy (both have iOS apps).
- **Away from home**: Tailscale on the main Neko and the phones; nothing is
  exposed to the internet. Satellites do not need it.

### Reliability
- Boot the main Neko from an SSD, or back up regularly; SD cards wear out
  under database writes.
- If the main Neko is down no alerts are sent; the buzzer on each leak
  Whisker still sounds.

## Open questions
- Whisker board-level sleep current: measure before PCB layout
  (`power.md`).
- Bootloader and wireless update method on the Pro Micro board.
- How many satellite listeners the house needs; to be found by walking a
  running Whisker around it.
- Pull-up value for reliable detection through the sensing rope.
- Pushover versus ntfy.
- Tailscale free-plan limits: not yet confirmed against their site.
- Frameworks and libraries for the rest of Neko (MQTT client, API,
  database access).
- How the iOS app is distributed to the second phone (TestFlight builds
  expire after 90 days) and how alerts reach it: Apple's push service
  directly from Neko, or Pushover / ntfy to begin with.
- How Neko reports its own faults with no display, for example a status
  LED or a notification when it starts.
