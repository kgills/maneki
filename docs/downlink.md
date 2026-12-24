# Proposal: a connection slot for Whisker

Status: proposal, except transmit power control, which is built (see
Transmit power). The connection slot exists only as a prototype. Every current and time below
marked "estimate" comes from typical nRF52840 datasheet figures, not a
measurement. `protocol.md` describes what the firmware does today.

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

Bench prototype: `slot.conf` adds MCUmgr's image group behind the SMP
Bluetooth service (the SDK's `CONFIG_NCS_SAMPLE_MCUMGR_BT_OTA_DFU`), so an
image can be sent in a connection slot. The node confirms a new image after
its first report. A connection may last up to 180 s. CI builds are signed
with the Whisker key (`docs/releasing.md`), but there is no authentication
yet, so it is not for a node in use. CI's `whisker-slot-prototype` artifact holds the signed image to send.

Tested on 2026-12-20 on one module on USB power, about 3 m from the Pi
(signal -60 to -83 dBm), with the normal listener stopped. The Pi ran
`smpmgr`'s library (smpclient 7.4, through BlueZ) from a bench script that
reads the packet id from reports and connects about 15 s before the next
slot. Kernel and BlueZ give up a connection attempt after about 20 s, so
trying at random mostly misses the 1.5 s slot.

| Case | Result |
|---|---|
| Catch a slot | 7 of 7 tries; connected 18 to 20 s after starting |
| Send the update build (180 KB) | 21.5 and 21.7 s, 8.3 to 8.4 KB/s |
| Send the normal build (133 KB) | 16.6 s, 8.0 KB/s |
| Update that confirms itself | Runs, confirms after its first report, stays after a restart |
| Update with no MCUmgr, so it cannot confirm itself | Runs once; the old image comes back |

- The first try failed: on USB power the application restarts once at
  start-up, and a new image did so before confirming itself, so MCUboot
  went back. An image on trial now confirms first and restarts after.
- Not tested: battery power, edge of range, a connection or swap cut off
  part way, and the charge of a whole update.

Dropped connections, 2026-12-22. One module in the lamp of
`docs/light/README.md`, about 1 m from a PC's Bluetooth adapter (Intel,
BlueZ, smpclient 7.5), each update written over the previous image:

| Build receiving the update | Connections | Dropped |
|---|---|---|
| With `debug.conf`, before the fix | 9 | 6 |
| Without `debug.conf`, before the fix | 2 | 0 |
| With `debug.conf`, with the fix | 3 | 0 |
| Without `debug.conf`, with the fix | 1 | 0 |

- Each drop came about 3 s into the transfer, and the node logged
  disconnect reason 0x28 (instant passed) on the two that were logged.
  The next connection carried on from where the last one stopped, so
  every update did arrive.
- The fix is `CONFIG_SOC_FLASH_NRF_PARTIAL_ERASE`: a page erase is split
  into steps of a few milliseconds, so the radio is never silent for the
  85 ms of a whole page. An update of 189 to 215 KB took 16.9 to 19.1 s
  with it (about 11 KB/s).
- Why only the debug build dropped is not known. The numbers are small,
  and the Pi was not tried.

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

The saving is limited: about 2.7 uA of the 8.5 uA average between +8 and
-8 dBm (`power.md`).

Scan requests were first rejected as an acknowledgement, because any phone
scanning nearby sends them and the listener scanned passively. Accepting
them from one address only, and an active listener, remove both objections.

#### Power from answered slots

The plan above has Neko decide, and tell the node over a connection. The
firmware does it without one: the node tests for itself how weakly it can
send and still be heard. This is in the normal build, and off until the
listener's address is set.

- Every fourth report is a slot: it is sent 10 dB weaker than the others
  and is scannable. A listener that scans actively
  (`neko-listen --active`) answers with scan requests. An answer proves
  that the listener heard the node at that power, so ordinary reports
  have at least 10 dB to spare.
- Two scan requests make a slot answered, and end its burst. Other
  listeners may therefore miss a slot's report, as they already may when
  Neko connects.
- `CONFIG_WHISKER_NEKO_ADDRESS` is the listener's public address, or its
  random static address with `CONFIG_WHISKER_NEKO_ADDRESS_RANDOM=y`. The
  controller answers that address only. If it is empty, power control is
  off: every report is sent at +8 dBm and the node answers no scanner.

| Event | Slots | Other reports |
|---|---|---|
| Reset | +8 dBm | +8 dBm |
| Slot answered | One level weaker | 10 dB above the slot, at most +8 dBm |
| Slot not answered | At least 4 dB stronger, and no weaker level is tried until 15 slots have been answered | The same rule |
| Second miss in a row | +8 dBm | +8 dBm |

- A slot that brings no scan request at all, and was not sent at full
  power, is sent again at once at +8 dBm with the same packet id. Testing
  a weaker level therefore does not cost a report.
- The weakest slot is -20 dBm, so reports never go below -8 dBm. Below
  that there is little to save (`power.md`).
- At one report a minute a slot comes about every 4 minutes. Stepping all
  the way down takes about 50 minutes, the wait after a miss is about an
  hour, and going back to full power takes up to about 8 minutes.
- The rules are in `firmware/lib/power_policy`, with tests that run on a
  PC. `CONFIG_WHISKER_POWER_MARGIN_DB`, `CONFIG_WHISKER_POWER_HOLD_SLOTS`
  and `CONFIG_WHISKER_POWER_READINGS` change the figures above.
- With `slot.conf` added the slot is connectable as well, and a connection
  counts as an answer.

With power control on, each report carries the power it was sent at
(`protocol.md`).

Set the address for a build in a file of your own, for example
`-- -DEXTRA_CONF_FILE=/path/to/neko.conf` holding
`CONFIG_WHISKER_NEKO_ADDRESS="B8:27:EB:12:34:56"`.
Without a local SDK, run the Firmware workflow by hand on GitHub with
the listener's address (`neko_address`). It builds the normal and debug
firmware with that address and uploads them as `whisker-neko`. On a Pi,
`bluetoothctl list` shows the address.

Limits and open points:

- If the path gets worse suddenly, up to three reports can be lost before
  the next slot shows it. The 10 dB margin is there for that.
- A slot missed at full power is not sent again.
- A scan request's address is not authenticated. Another device could copy
  Neko's address and hold a node's reports at -8 dBm.
- One address only, so one listener. The address is fixed when the
  firmware is built; it should become a setting.
- It uses Nordic's SoftDevice Controller, as the rest of the firmware does.
  The node sends every burst on one advertising set of its own, because
  Zephyr reports scan requests only for such a set; its advertisements are
  still legacy ones. The results below were taken with Zephyr's own
  controller, which this replaced, and have not been repeated with
  Nordic's.

##### Results against a Pi, 2026-12-16

One unmodified module on USB power, a debug build with a report every 5 s
in place of 60 s to save time, and a Raspberry Pi Zero 2 W running
`neko-listen --active`. Signal figures are medians at the Pi.

| | About 3 m | Another room, edge of range |
|---|---|---|
| Reports received | 495 of 495, 51 minutes | 402 of 404, 42 minutes |
| Ordinary reports settled at | -8 dBm | +8 dBm |
| Their signal at the Pi | -79 dBm | -93 dBm |
| Slots | Settled at -20 dBm, 59 of 59 answered there, at -91 dBm | +8 dBm mostly; tried down to 0 dBm |

- Near the Pi the node stepped down twice, with one miss on the way, at
  +7 dBm. Just after the period in the table one slot at -20 dBm was not
  answered, while logs were being copied from the Pi over Wi-Fi. Whether
  the two are related is not known.
- When the Pi scanned passively for 4 minutes, the first slot brought no
  answer and was sent again at full power. The second, 28 s later, put all
  reports back at +8 dBm. No report was lost. The node stepped down again
  once active scanning resumed and the wait was over.
- In the other room both lost reports were sent at +8 dBm, so power
  control did not cause them. 9 of 88 slots at +8 dBm were not answered.
  Ordinary reports stayed at +8 dBm throughout. All 13 slots sent at less
  than that arrived, one of them only as a repeat at full power.
- Overnight, 2026-12-16 to 17, the normal build with a report a minute,
  in a spot between the two above (-82 dBm at the Pi at +8 dBm). The Pi,
  which also ran its normal service, received all 863 reports in 14.7
  hours, at least two advertisements of each.

  | Ordinary reports at | +8 dBm | +6 dBm | +2 dBm | 0 dBm | -4 dBm |
  |---|---|---|---|---|---|
  | Reports | 98 | 324 | 195 | 27 | 3 |
  | Signal at the Pi | -82 dBm | -85 dBm | -88 dBm | -90 dBm | -93 dBm |

  It reached +2 dBm in about half an hour. After that it tried a weaker
  level about once an hour; such a test usually went unanswered and put
  it back to +6 dBm, or twice to +8 dBm, with no report lost.
- From the burst charges in `power.md`, the reports above averaged about
  0.24 mC against 0.28 mC at +8 dBm, which saves roughly 0.7 uA of an
  8.5 uA average. That is an estimate, not a measurement.
- Not tested: other units, and the current of this version of the method.

##### Tried first: power from signal strength

An earlier version (pull request 36, closed) worked out its power from how
strongly the listener's scan requests arrived, on the basis that a path
loses the same both ways. What it showed:

- The two ends do not read alike. Against the Pi the result was 12 to
  21 dB too hopeful. An nRF5340 DK at 1 m was 7 dB out. Each kind of
  listener would need its own correction.
- With 20 dB of correction it stayed between +3 and +8 dBm at about 3 m,
  where the present method settles at -8 dBm. Overnight the Pi received
  all 588 of its reports.
- Three other devices in the house scan all the time, so accepting one
  address only is needed in practice.
- BlueZ's own scanner uses a random address that changes.
  `neko-listen --active` uses the Pi's public address.

## Security

Today nobody can send anything to a Whisker. A connectable node can be
connected to by any Bluetooth device in range, so before this ships:

- Firmware images are signed, and the node accepts only those signed with
  our key. Done for CI builds: see Signing in `releasing.md`.
- Settings and update commands need an authenticated, encrypted
  connection, using a key per node set when the node is first flashed or
  paired. Prototype in `slot.conf`, see Pairing.
- A connection that does not authenticate within a few seconds is dropped,
  and repeated failures close the slots for a while. Someone nearby could
  otherwise drain the battery by connecting repeatedly.

## Pairing

Prototype in `slot.conf` (`src/pairing.c`, `src/usb_command.c`): LE Secure
Connections with out-of-band (OOB) data passed over USB.

1. The node is plugged into a computer by USB. Sending `oob` on its USB
   serial port makes new OOB data, answered as one line:
   `oob <address> <public|random> <random value> <confirm value>`.
2. The line goes to Neko, over SSH when the computer is not Neko.
3. Neko loads it as the node's remote OOB data and pairs in the node's
   next slot. Neko has to be the one to start the pairing.

`scripts/pair-whisker.sh` does all three, with `neko-update pair` on Neko
(`hub/README.md`).

- The pairing is authenticated (security level 4): a device in radio
  range cannot take part without the OOB data. The node refuses any
  pairing without it (Secure Connections Only), and any pairing at all
  without USB power.
- The OOB data is good for one pairing, and is lost at a reset.
- One bond, kept in the storage partition, which flashing over USB does
  not touch. A new pairing replaces it.
- MCUmgr answers only over an authenticated link
  (`BT_PERM_RW_AUTHEN`), so only the paired Neko can send an update. Its
  group that would erase the storage partition is off.
- The OOB data crosses the computer and the network; anyone who can read
  it before the pairing could pair instead. Use SSH, and pair at once.

Tested on 2026-12-24 on one module on USB power, plugged into a Mac, with
the Pi on the same network about 3 m away. The Mac read the OOB data over
USB and sent it to the Pi over SSH. The Pi loaded it through the kernel's
management socket (`btmgmt remote-oob` hung when run from a script) and
paired through BlueZ, with the adapter pairable only for the pairing.

| Case | Result |
|---|---|
| Pair with the OOB data | Paired and bonded within a second of connecting |
| Read MCUmgr's image list, next slot | Works; encrypted with the bond, no new pairing |
| Send an update (219 KB) over the paired link | 25.7 s; the new image runs and confirms itself |
| Read after the update's two restarts | Works with the same bond |
| Remove the bond on the Pi only, then read | Refused: Insufficient Encryption, then Pairing Failed "OOB not available" |
| Pair again with new OOB data | Replaces the node's bond; reading works |

- Two faults found on the way, both fixed: the node claimed to hold Neko's
  OOB data, so Zephyr asked it for both sides' data and the pairing
  stalled; and making OOB data on the system work queue blocked the
  Bluetooth stack.
- BlueZ asks for "No bonding" unless the adapter is pairable, and then
  nothing is kept.
- Not tested yet: pairing refused on battery power.

## Effect on Neko

- The listener owns the Bluetooth controller through a raw HCI socket.
  For now `neko-update` (`hub/README.md`) hands the controller to BlueZ
  for each connection: it stops the listener about 15 s before the slot
  and starts it again when the connection is over. It times the slots
  from the node's reports on MQTT.
- Reports from other nodes are missed meanwhile: about a minute for a
  read, about 1.5 minutes for an update. Alarms repeat for minutes, so
  this should not lose one, but it suits occasional updates by hand, not
  routine use. Connecting from within the listener would avoid it.
- Undecided: MQTT topics for requests and results, so that updates can be
  asked for from elsewhere than a shell on Neko.

Tested on 2026-12-24 with `neko-update` on the Pi and the Whisker on USB
power, about 3 m away, with the listener running between connections:

| Case | Result |
|---|---|
| `info` | Images read in the first slot, 3 min 47 s in all |
| `send` CI's develop build (219 KB) | Sent in 29.1 s (7.5 KB/s) in the first slot; next slot: the new image runs, confirmed. 8 min 42 s in all |
| `pair-whisker.sh` from a Mac | Paired and bonded in the first slot; adapter not pairable afterwards |
| `send` the same image again, with the new bond | Nothing sent: "already runs this image" |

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
6. Transmit power control: done without a connection (see Transmit power).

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
