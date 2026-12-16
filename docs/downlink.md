# Proposal: a connection slot for Whisker

Status: proposal. Nothing here is built, and every current and time below
marked "estimate" comes from typical nRF52840 datasheet figures, not a
measurement. `protocol.md` describes what the firmware does today: it only
broadcasts.

## Purpose

Let Neko send something to a Whisker, about every five minutes, without
spending much battery. Uses, in order of value:

1. Wireless firmware updates.
2. Settings, such as the report interval or an alarm threshold.
3. Transmit power chosen per node.

## Proposal in short

Every fourth report is sent as a *connectable* advertisement. After each
packet of such a report the Whisker's radio listens for a fraction of a
millisecond, as Bluetooth LE requires. If Neko has something for that node
it connects then. If not, it does nothing and the node goes back to sleep.

| Property | Today | Proposed |
|---|---|---|
| Reports 1, 2 and 3 of 4 | Non-connectable (`ADV_NONCONN_IND`) | Unchanged |
| Every 4th report (packet id divisible by 4) | Same as the others | Connectable (`ADV_IND`), same payload |
| Time between slots | - | About 4 minutes (4 x 61.5 s) |
| Slot length | - | The normal 1.5 s burst |

Every fourth, not every fifth: the packet id wraps from 255 to 0, and 256
divides evenly by 4, so the slots stay evenly spaced across the wrap.

The payload does not change, so listeners keep decoding slot reports as
ordinary ones. A connectable advertisement also answers scan requests;
the scan response is empty.

## Alternative considered: the Whisker scans

The Whisker could instead turn its receiver on every five minutes and
listen for a command broadcast by Neko.

| | Connectable slot | Whisker scans for 150 ms |
|---|---|---|
| Extra average current (estimate) | 0.2 to 0.3 uA | 3 uA |
| Neko must transmit | Only when it has work | All the time, to be caught in the window |
| Carries a firmware update | Yes, over the connection | No, it needs a connection as well |

For scale, the modified module averages about 7.6 uA (`power.md`).

Estimates: a slot is about 12 advertising events on 3 channels, each with
0.2 to 0.3 ms of listening at 6 mA, every 246 s. Scanning is 150 ms at
6 mA every 300 s.

## Sequence

1. Something on the main Neko queues work for a node.
2. The main Neko picks the listener that hears the node best and sends it
   the request over MQTT.
3. That listener waits for the node's next slot and connects. The slot is
   recognisable by its advertising type and predictable from the packet
   id, so the listener can be ready beforehand.
4. Both sides authenticate (see Security), transfer, and disconnect.
5. The listener reports the result over MQTT. If the slot was missed it
   tries the next one.

The Whisker ends a connection that has been idle for a few seconds, and
limits the total length of any connection, so that a fault on Neko's side
cannot drain the battery.

## Uses

### Firmware updates

The usual Zephyr route: MCUboot checks and swaps signed images, and MCUmgr
receives them over the connection.

- The image is about 90 KB today and will grow with connection support and
  MCUmgr. At a 15 ms connection interval 90 KB takes about 12 s of radio
  time on a strong link and 16 s on a weak one (see Prototype results).
  Writing flash and confirming blocks come on top and are not measured.
- One minute with the radio busy at about 5 mA is under 0.1 mAh
  (estimate), so updates do not matter to battery life.
- The node refuses an update when its battery is low.
- A new image must confirm itself after it starts, for example by sending
  reports and accepting a connection. Otherwise MCUboot goes back to the
  old one.

#### Boot stages

Decided: the modules' Adafruit UF2 bootloader stays as it is, and MCUboot
is added after it.

| Stage | Job |
|---|---|
| Adafruit UF2 bootloader (unchanged) | Drag-and-drop flashing over USB; recovery when a later stage is broken |
| MCUboot (added) | Checks the image signature, swaps in a new image, goes back to the old one if it does not confirm itself |
| Whisker application | Reports; receives a new image over the connection into the second slot |

- The SDK's layout for this bootloader leaves 792 KB (0x26000 to 0xEC000)
  for code: enough for MCUboot and two slots of about 350 KB.
- The flash layout is in `firmware/app/partitions.dtsi`. The UF2 bootloader
  writes only below 0xAD000, so MCUboot and slot 0 sit below that. Slot 1
  reaches above it and is filled by the application.
- Flashing over USB also blanks MCUboot's update state in slot 0.
  Otherwise an unconfirmed update could be rolled back over the image just
  flashed. An update already waiting in slot 1 is not cleared.
- Recovery needs USB and a double-tap on reset, not a debug probe.
- Someone with USB access can still install anything. The signature
  protects the wireless route, not the physical one.
- Tested on 2026-12-13 on one bare module, with both images loaded over
  USB and the first one asking for the swap:

  | Case | Result |
  |---|---|
  | Start after flashing, and after a reset | Application runs |
  | Double-tap on reset | UF2 bootloader opens |
  | Update that does not confirm itself | Runs once; the old image returns at the next reset |
  | Update that confirms itself | Stays after a reset |
  | One bit changed | Refused; the old image keeps running |
  | Intact, but signed with another key | Refused; the old image keeps running |
  | USB flash while an update is unconfirmed | The flashed image runs and stays |
  | USB power pulled by hand during a swap, three times | The new image runs each time once power returns |

  A swap took a few seconds. In the power tests the cut came after the
  update was requested and before the swap was complete: had the new image
  already been marked as tried, it would have been rolled back. How far
  each swap had got is not known. Not tested: losing power during a
  rollback, receiving an image over the air, and the idle current with
  MCUboot.

The bootloader has a wireless update mode of its own. From its source
(version 0.6.0, the one on the test module) it is not suitable: it checks
only a CRC, has no signature or authentication, and erases the application
before receiving the new one, so an interrupted transfer leaves the node
dead until it is reflashed over USB.

#### USB

Separately from all of this, the application can show a USB serial port
while USB power is present, and restart into the UF2 bootloader when the
computer asks (the usual "open at 1200 baud" signal). That removes the
double-tap. USB must be completely off on battery: an always-on USB
console held the idle current near 2 mA (`power.md`).

### Transmit power

Neko already measures each node's signal strength and counts missing
packet ids, so it has the feedback that power control needs. The node does
not need an acknowledgement for each report. Neko would lower the power of
a node that is heard strongly, with these rules on the node:

- Start at full power after every reset.
- A lower setting expires after a day unless Neko renews it. A node that
  can no longer be heard therefore returns to full power by itself.
- Alarms are always sent at full power.

The saving is limited. At 0 dBm the radio accounts for about 4 uA of the
average; the cost at +8 dBm has not been measured. Do this last, and only
if that measurement shows it is worthwhile.

Scan requests were considered as an acknowledgement for every report and
rejected. Any phone scanning nearby sends them too, and the listener scans
passively.

#### Power from scan requests

The plan above has Neko decide, and tell the node over a connection. A
connection costs the node far more than a report does, so the firmware
does it a cheaper way: the node measures the path itself, in a slot every
fourth report. This is in the normal build, and off until the listener's
address is set.

- A slot's advertisement is scannable but not connectable. A listener
  that scans actively (`neko-listen --active`) answers it with a scan
  request. With `slot.conf` added, the slot is connectable as well.
- The controller reports each scan request with the signal strength it
  arrived at. A radio path loses the same in both directions, so that
  figure tells the node how strongly Neko hears it.
- The node ends the slot's burst once Neko has sent three scan requests
  or connected. It uses the weakest of the three, because single readings
  of one path differ by 10 dB or more. A slot that hears fewer runs the
  whole burst and uses what it heard. Other listeners may miss a slot's
  report, as they already may when Neko connects.
- `CONFIG_WHISKER_NEKO_ADDRESS` is the listener's public address, or its
  random static address with `CONFIG_WHISKER_NEKO_ADDRESS_RANDOM=y`. The
  controller answers scan requests from that address only, so phones and
  other scanners cannot change a node's power. If it is empty, power
  control is off: every report is sent as before, at +8 dBm, and the node
  answers no scanner.

The node then sets its power for the reports up to the next slot:

| Event | Power |
|---|---|
| Reset | Full, +8 dBm |
| Slot with no scan request from Neko | Full |
| Scan requests heard, more power wanted | The wanted level, at once |
| Scan requests heard, less power wanted | One level lower per slot |
| Neko connected | Unchanged |

The wanted power is `target - heard + Neko's power`: the weakest of the
chip's levels (+8 to -20 dBm) that should still reach Neko at the target
strength. The defaults are a target of -80 dBm and 20 dBm for Neko's
power (`CONFIG_WHISKER_NEKO_TX_POWER`). The second is an effective figure:
it also takes in how differently the two ends measure signal strength. It
comes from one Pi Zero 2 W and one node, below.

With power control on, each report carries the power it was sent at and,
if Neko sent a scan request in the last slot, the strength it arrived at
(`protocol.md`). Neko can then set its own reading of the node beside the
node's reading of Neko.

Set the address for a build in a file of your own, for example
`-- -DEXTRA_CONF_FILE=/path/to/neko.conf` holding
`CONFIG_WHISKER_NEKO_ADDRESS="B8:27:EB:12:34:56"`.

Limits and open points:

- It needs Zephyr's own Bluetooth controller, so the normal build now
  uses it in place of Nordic's SoftDevice Controller, which reports scan
  requests without their signal strength. The SDK marks Zephyr's
  controller experimental. It draws no more current (`power.md`).
- A scan request's address is not authenticated. Another device could
  copy Neko's address and lower a node's power. The node returns to full
  power at the first slot in which it does not hear a scan request.
- One address only, so one listener. With several, the node should keep
  readings for each listener's own address and set its power for the one
  it hears best. Two listeners answering the same advertisement will
  also collide at times; how often has not been measured.
- The address is fixed when the firmware is built. It should become a
  setting, given at first setup and changed over an authenticated
  connection.
- Run against one Pi, with one node. Other units may need another value
  of `CONFIG_WHISKER_NEKO_TX_POWER`.
- The node cannot tell that Neko misses its ordinary reports, only that a
  slot brought no scan request.
- On battery the node stepped from +8 to -8 dBm and its average current
  fell from 8.5 to 5.8 uA (`power.md`).

Bench results, 2026-12-15, an unmodified module on USB power, with a PC
scanning through BlueZ about a metre away. This was the first form of
the code, built with `slot.conf`: its slots were connectable, and with
no address set it took scan requests from any device.

- With no address set, the node heard a scan request in every slot and
  lowered its power one level per slot (+7, +6, +5 dBm). The requests it
  acted on, at -66 to -77 dBm, were not the PC's.
- A debug build that logs every scan request showed four scanners in one
  slot: the PC, at -45 to -57 dBm, and three devices with public addresses
  from one maker, at -64 to -84 dBm, which scan all the time. The address
  filter is therefore needed in practice, not only for safety.
- BlueZ sends its scan requests from a random address that changes, so
  the PC could not be the filtered address. The listener's own scanner
  uses the public address. On the PC it ran but received nothing, so it
  has not been tried with the prototype.
- The PC heard the node at -51 to -55 dBm while the node, at +8 dBm, heard
  the PC at about -50 dBm. The PC's transmit power is not known.
- With one of the three fixed scanners set as the address, the log showed
  requests from that address only. The first slot ended after three
  requests (-72, -72, -73 dBm) and set +7 dBm. The next heard two in the
  whole burst (-75 dBm twice) and set +6 dBm. Reports carried the same
  figures.
- Flashing used the 1200-baud command three times with no reset, except
  when leaving a debug build.

Bench results with the normal build, 2026-12-15. The same module on USB
power, built with the address of an nRF5340 DK. The DK stood in for a
listener: it scanned actively from its random static address at its
default power, taken as 0 dBm, and printed every advertisement it
received. The boards were on one desk. 53 minutes, 52 reports.

- Slots are scannable and not connectable. Every one of the 13 slots got
  three scan requests from the DK and ended after three or four
  advertisements. Requests from other scanners in the room did not
  reach the firmware.
- The node heard the DK at -23 to -28 dBm and stepped down one level per
  slot, from +8 to -20 dBm, its lowest, in 45 minutes. It then stayed
  there.
- The DK received all 52 reports, 9 to 14 advertisements of each normal
  burst.

| Node power | DK heard the node at |
|---|---|
| +7 to +4 dBm | -24 to -28 dBm |
| +3 dBm | -25 to -31 dBm |
| +2 dBm | -30 to -32 dBm |
| 0 dBm | -32 to -33 dBm |
| -4 dBm | -36 to -38 dBm |
| -8 dBm | -39 to -40 dBm |
| -12 dBm | -43 to -44 dBm |
| -16 dBm | -46 to -49 dBm |
| -20 dBm | -52 to -56 dBm |

- From 0 dBm down, the DK's reading follows the node's power step for
  step, so the power really changes. Above +3 dBm it does not move: at
  this distance the DK's receiver is at the top of its range.
- With both at 0 dBm the DK heard the node at -33 dBm while the node
  heard the DK at about -26 dBm. The node's figure is 7 dB the more
  hopeful, so it would set its power about 7 dB too low. Not explained:
  the two chips may read signal strength differently, the DK may send
  above 0 dBm, or the short distance may distort it. Against a Pi the
  difference was larger, below.

Results against a Pi, 2026-12-15. The same module on USB power, built with
the address of a Raspberry Pi Zero 2 W that ran `neko-listen --active`. The
Pi's figures are the median of all the copies of a report it received.

- `neko-listen --active` works on the Pi. Its scan requests come from the
  Pi's public address. Every slot the node logged while the Pi scanned
  actively brought two or three of them.
- With Neko's power taken as 0 dBm, the default until then, the node set
  its power far too low. In another room, at the edge of the range, it
  stepped from +8 to 0 dBm, where the Pi heard it at about -97 dBm
  against a target of -80. All 32 reports up to then still arrived. Moved
  to about 3 m, it went on down to -16 dBm and about -93 dBm at the Pi.
- The figure Neko's power should have had, from the 20 slots with a
  reading at both ends:

  | Place | Slots | Mean | Range |
  |---|---|---|---|
  | Another room | 4 | 16 dBm | 12 to 21 dBm |
  | About 3 m | 16 | 18 dBm | 12 to 21 dBm |

  It is much the same near and far, so one correction serves both. Why it
  is so large is not known: the Pi may send well above 0 dBm, or read
  signals as weaker than the node does. The default is now 20 dBm, near
  the top of the range, because too little power loses reports and too
  much only costs current.
- With 20 dBm at about 3 m, and a report every 5 s to save time, the node
  moved between +3 and +5 dBm. The Pi mostly heard it at -72 to -75 dBm.
- When the Pi scanned passively for 75 s, the node went back to +8 dBm at
  the next slot. When active scanning resumed it heard the Pi at the next
  slot and stepped down again.
- With 20 dBm in the other room the node stayed at +8 dBm through all 13
  slots, hearing the Pi at -73 to -81 dBm. The Pi received all 52 reports,
  at -88 dBm (median).
- The normal build, with a report every 60 s, ran there for 62 minutes.
  The Pi received all 62 reports, at -82 dBm (median), and at least three
  advertisements of each. The node stayed at +8 dBm, hearing the Pi at
  -70 to -79 dBm.
- The same build ran overnight about 3 m from the Pi, for 10 hours. The Pi
  received all 588 reports and was heard in all 147 slots, at -67 dBm
  (median). The node settled at +7 dBm, between +5 and +8. The Pi heard
  the first copy of each report at -72 dBm (median), 8 dB above the
  target: at that spot about 12 dBm would have done for Neko's power.
- Not tested yet: report loss over hours at 0 dBm or less, and other
  units.

## Security

Today nobody can send anything to a Whisker. A connectable node can be
connected to by any Bluetooth device in range, so before this ships:

- Firmware images are signed, and the node accepts only those signed with
  our key.
- Settings and update commands need an authenticated, encrypted
  connection, using a key per node set when the node is first flashed or
  paired.
- A connection that does not authenticate within a few seconds is dropped,
  and repeated failures close the slots for a while. Someone nearby could
  otherwise drain the battery by connecting repeatedly.

## Effect on Neko

- The listener owns the Bluetooth controller through a raw HCI socket and
  scans passively. Connecting means handing the controller to BlueZ, or
  adding connection support to the listener. Undecided.
- The listener may miss reports from other nodes while it is connected.
  Alarms repeat for minutes, so a short connection should not lose one;
  long transfers need checking against this.
- New MQTT topics are needed for requests and results.

## Effect on the planned heartbeat

`architecture.md` plans routine reports about hourly instead of every
minute. One slot in four would then come every four hours. When that
change is made, choose between making every heartbeat a slot (up to an hour
of delay) and sending extra slots between heartbeats. An extra slot costs
a whole burst, 0.24 mC at 0 dBm, or about 0.8 uA averaged at one every
five minutes.

## Steps

1. Agree on this proposal.
2. Prototype the connectable slot alone, with no services behind it.
   Measure the burst charge against a normal burst, as in `power.md`.
3. Connect from the Pi and measure how often a slot is caught, near and at
   the edge of range.
4. Start MCUboot from the UF2 bootloader, then prove an update, including
   a deliberately broken image that must roll back.
5. Add authentication and settings. No node in use gets connectable
   firmware before this step.
6. Reconsider transmit power control.

`protocol.md` changes in the same pull request as the firmware that first
sends slots for real use.

## Prototype results

2026-12-13, steps 2 and 3. Firmware built with `slot.conf` on one bare
module at 0 dBm, on USB power. A Raspberry Pi Zero 2 W ran
`neko.slot_probe` for an hour from the raw HCI socket, with the normal
listener stopped. Median signal -92 dBm, so this is a weak link.

| | Count |
|---|---|
| Reports sent / heard | 58 / 56 |
| Slots sent / heard | 14 / 13 |
| Connected, of the slots heard | 13 |
| Node answered, of the connections | 13 |

- Connecting took 0.1 to 0.2 s after the first packet heard. The answer to
  one request arrived 0.4 to 1.5 s after the attempt started.
- In a one-minute trial before this run, the only attempt, at the first
  report after a reset, timed out. Cause not found.
- The raw HCI socket is enough to open and close a connection. The
  kernel's Bluetooth stack also acted on it and sent a request of its own,
  which a real implementation must allow for.
- A slot burst with nothing connecting took 0.366 and 0.370 mC against
  0.246 mC for a normal burst, about 50 % more. At one slot in four that
  adds about 0.5 uA to the average current (`docs/power.md`,
  2026-12-14). Measured before the core regulator ran as a switching
  converter (#33), which cut a normal burst to 0.164 mC; the slot burst
  was not measured again after that.
- Not measured: the charge of an actual connection, and other nodes'
  reports missed during a connection.

## Open questions

- BlueZ or the raw HCI socket for connections.
- How each node gets its key, and how Neko stores it.
- Whether the slot should stay on when a node's battery is low.

### Transfer rate

2026-12-13, same module, place and Pi, 0 dBm, on USB power. In each slot
`neko.slot_probe --transfer 20` sent data for 20 s, which the node's radio
acknowledged and its Bluetooth stack dropped. Radio packets of up to 251
bytes, 244 bytes of data in each, 1 Mbit/s (the Pi's controller has no
2 Mbit/s mode). Three transfers per interval, in turn:

| Connection interval | KB/s, each transfer | Mean | 90 KB takes |
|---|---|---|---|
| 15 ms | 4.6, 5.8, 6.0 | 5.5 | 16 s |
| 30 ms | 4.5, 4.8, 4.4 | 4.6 | 20 s |
| 50 ms | 3.9, 3.9, 3.5 | 3.7 | 24 s |

- All 9 slots were heard and connected, and no connection was lost during
  a transfer. Median signal -90 dBm; -86 to -99 dBm at the slots.
- With 27-byte radio packets, in shorter transfers of 2 to 4 s: 4.8 and
  4.6 KB/s at 15 ms, 1.5 KB/s at 50 ms.
- The Linux kernel closes a connection after about 2 s when none of its own
  sockets uses it. The tool holds a raw L2CAP socket open to prevent that.
- Not measured: +8 dBm, and a real update with MCUmgr, which waits for
  replies and writes flash.

The same test with the module in the same room as the Pi, median signal
-72 dBm:

| Connection interval | KB/s, each transfer | Mean | 90 KB takes |
|---|---|---|---|
| 15 ms | 7.6, 7.6, 7.7 | 7.6 | 12 s |
| 30 ms | 5.5, 5.6, 5.6 | 5.6 | 16 s |
| 50 ms | 4.8, 4.9, 4.8 | 4.8 | 19 s |

- All 36 reports and all 9 slots were heard, and every slot connected.
- The rate barely changed while the signal varied from -67 to -81 dBm, so
  the signal is not the limit here. At 50 ms it equals one 251-byte packet
  per connection event; at 15 ms, one in about every two events. That
  suggests the Pi's controller sets the limit, which is not confirmed.

At the edge of range: 2026-12-15, the module in another room, median
signal -95 dBm (-89 to -101), still at 0 dBm and on USB power. The build
was the rebased prototype, started through MCUboot.

| Connection interval | KB/s, each transfer | Mean | 90 KB takes |
|---|---|---|---|
| 15 ms | 5.7, 4.9, 4.7 | 5.1 | 18 s |
| 30 ms | 4.5, 3.5, 3.6 | 3.9 | 23 s |
| 50 ms | 2.9, 3.0 | 2.9 | 31 s |

- 33 of 34 reports and all 9 slots were heard. 8 of the 9 connected, and
  each of those answered and finished its 20 s transfer.
- One attempt, at 15 ms and -96 dBm, timed out after 2 s without a
  connection.
- Two connections ended with a link timeout (0x22) instead of the normal
  close; both had sent data for the full 20 s. When in the close the link
  was lost is not known.
- Connecting took 0.1 to 0.4 s, and the first answer 0.2 to 0.7 s.
- The rate fell by about a third against the weak link at -90 dBm, most at
  the longer intervals. For an update, a short interval and retries
  matter more at this range.
- With the same module and place, the normal build at +8 dBm was heard
  about 8 dB stronger than at 0 dBm (#25). The prototype was not tried at
  +8 dBm.
