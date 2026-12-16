# Whisker advertisement protocol

The contract between Whisker firmware and Neko. Change this file in the same
commit as the code on either side.

Status: the format below is implemented by the firmware and decoded by
the Neko listener (`hub/`). Reports from firmware 0.1.0 on a bare Pro Micro
module were received and decoded by a Raspberry Pi Zero 2 W on 2026-12-09.

## Transport

Whisker sends Bluetooth LE legacy advertisements and nothing else. It does
not accept connections. It answers scan requests only from Neko's
listener, and only if it was built with the listener's address (see
Power control).

| Property | Value |
|---|---|
| Advertising type | Non-connectable, non-scannable, undirected. With power control on, every fourth report (packet id divisible by 4) is a slot, which is scannable instead |
| PHY | 1M |
| Transmit power | +8 dBm, the nRF52840's maximum. With power control on, +8 to -8 dBm, and down to -20 dBm in a slot |
| Address | The node's static random identity address. It does not change, and it is how Neko tells nodes apart |
| Payload format | [BTHome v2](https://bthome.io/format/), unencrypted |

## Timing

| Event | Behaviour |
|---|---|
| Report | Every 60 s the node takes its readings and advertises them for 1.5 s, at 100 to 150 ms between advertisements |
| Power control slot | A slot ends as soon as the listener has sent two scan requests, so it can be shorter than 1.5 s. The scan response is empty. If it brings none, and was not sent at full power, the report is sent again at once at +8 dBm with the same packet id |
| Between reports | No advertising |
| Low battery | After three reports in a row with the supply voltage under 3400 mV (and no USB power), the node stops and sends nothing more until it is charged or reset. Its last reports carry the low voltage |

Every advertisement in one burst carries the same packet id, so Neko
treats repeats within a burst, and copies heard by more than one listener,
as a single report.

Alarm-triggered reports (a leak, a door opening) and a slower heartbeat are
planned and not implemented.

## Advertisement layout

An advertisement is at most 31 bytes:

| Bytes | Content |
|---|---|
| `02 01 06` | Flags: general discoverable, BR/EDR not supported |
| `nn 16` | Service data element: length, then type 0x16 |
| `D2 FC` | BTHome service UUID 0xFCD2, low byte first |
| `40` | BTHome device information: version 2, not encrypted, regular interval |
| ... | Objects, each one an id byte followed by its value |

There is no device name in the advertisement: it would take 9 of the 23
bytes available for objects.

Rules from the BTHome format that the firmware follows:

- Objects are in ascending object id order.
- Multi-byte values are little-endian.

## Objects

These are the objects Whisker can send. Which ones appear depends on the
node's build and on which readings succeeded; a failed reading is left out.

| Id | Object | Size | Value | Sent now |
|---|---|---|---|---|
| 0x00 | Packet id | 1 | Counter, increments once per report and wraps at 255 | Yes |
| 0x01 | Battery | 1 | Percent | No |
| 0x02 | Temperature | 2, signed | 0.01 C per count | Yes: the nRF52840's die temperature |
| 0x03 | Humidity | 2 | 0.01 % per count | No |
| 0x0C | Voltage | 2 | 1 mV per count: the node's supply (battery or USB) | Yes |
| 0x11 | Opening | 1 | 0 closed, 1 open | No |
| 0x15 | Battery low | 1 | 0 normal, 1 low | No |
| 0x20 | Moisture | 1 | 0 dry, 1 wet: the leak input | No |
| 0x22 | Moving | 1 | 0 still, 1 moving | No |
| 0x59 | Count, used for transmit power | 1, signed | dBm: the power this report was sent at | Only with power control on |
| 0x59 | Count, used for signal strength | 1, signed | dBm: how strongly the node heard the listener's scan request in its last slot. Left out if it heard none | Only with power control on |
| 0xF2 | Firmware version | 3 | Patch, minor, major, one byte each | Yes |

BTHome has no object for a radio figure in dBm, so power control uses
the unit-less signed count, 0x59, twice.
The order tells the two apart: transmit power is always first. A listener
that does not know 0x59 stops reading there and misses the firmware
version.

The temperature sent today is the chip's own, which reads above the air
around it. It is there to prove the path end to end before the SHT40
driver exists, and will be replaced by the SHT40 reading.

## Example

A node on firmware 0.1.0 reporting packet 9, 23.75 C and 3.987 V:

```
02 01 06  10 16 D2 FC 40  00 09  02 47 09  0C 93 0F  F2 00 01 00
```

| Bytes | Meaning |
|---|---|
| `02 01 06` | Flags |
| `10 16` | Service data element: 16 bytes follow the length byte |
| `D2 FC 40` | BTHome v2, unencrypted |
| `00 09` | Packet id 9 |
| `02 47 09` | Temperature 0x0947 = 2375, 23.75 C |
| `0C 93 0F` | Voltage 0x0F93 = 3987 mV |
| `F2 00 01 00` | Firmware 0.1.0 |

## Versioning

The firmware's major version changes when this format changes in a way an
older Neko cannot decode. Adding a new object id is not such a change: a
BTHome receiver stops parsing at an object it does not know, so new objects
with higher ids than the ones it understands are simply not seen.

## Power control

A node built with the address of Neko's listener sets its own transmit
power (`downlink.md`). The listener must scan actively
(`neko-listen --active`) and from its public address. A slot is sent
weaker than the other reports. While the listener answers, the node sends
both weaker, one level per slot. Two unanswered slots in a row put it back
at +8 dBm.

A node built without the address behaves as the rest of this document
says: it never answers a scanner, always sends at +8 dBm and sends no
0x59 objects.

## Not decided

- A connectable slot every few reports, so that Neko can send updates and
  settings to a node. Proposed in `downlink.md`.
- Encryption. BTHome supports AES-CCM with a per-device key, at a cost of
  8 bytes per advertisement.
- Whether alarms use the BTHome trigger-based flag.
- BLE long range (coded PHY), which needs extended advertising.
