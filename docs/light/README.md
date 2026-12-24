# Light: a Whisker inside a motion-activated lamp

Status: one lamp built and working on the bench (2026-12-22). A module
is wired in and runs the firmware described below. Not done: the lamp's
state in the reports and tuning in real use.

A Whisker variant that replaces the microcontroller of a bought,
rechargeable under-cabinet light. The lamp's own board keeps its LED
drivers, sensors, buttons, switch and battery charger. It does not use the
carrier PCB.

| Document | Contents |
|---|---|
| This page | Goals, wiring, power, firmware, tests and open questions |
| [lamp-board.md](lamp-board.md) | The lamp, its controls, its board and the original chip |
| [partial-schematic.svg](partial-schematic.svg) | Partial schematic; `python3 draw.py` regenerates it |

The notes come from [light-rebuild](https://github.com/kgills/light-rebuild/tree/544a385f0add9e70b76e7263e926d64e14cc152b)
at commit 544a385, which also has the board photos and the alternatives
that were considered (a resistor change, or a Padauk chip in place of the
original). New work on the lamp's firmware is recorded here.

## Goals

1. Choose how dark it must be before motion turns the light on.
2. Keep the light on longer after motion. Planned default: 60 s.
3. Detect motion from farther away. It now needs someone quite close.
4. Report to Neko like any other Whisker.

| Goal | What firmware can do |
|---|---|
| Light threshold | Adjustable: the light sensor is read by the ADC |
| On-time | Any |
| Motion range | Only if the light sensor is what limits it. The motion sensor's output is on/off, so firmware cannot change its sensitivity. See the tape test below |

## Wiring

The module is the same kind as in [`pinout.md`](../pinout.md): an nRF52840
Pro Micro ("SuperMini"). It fits in the lamp's case, about 20 cm from the
lamp board. The original chip, U2, is removed and the module is wired to
its empty pads. With U2 still fitted, both chips would drive the same nets.

| Lamp pad | Signal | Module pin | Firmware setup |
|---|---|---|---|
| B+ | Battery positive | B+ | - |
| U2 pad 11, or B- | Ground | GND | - |
| U2 pad 1 | Switch, right position: motion mode | P0.17 | Input, low when selected, no internal pull-up |
| U2 pad 3 | Switch, left position: on mode | P0.20 | Input, low when selected, no internal pull-up |
| U2 pad 14 | Left button: brightness | P0.22 | Input, internal pull-up |
| U2 pad 13 | Right button: colour | P0.24 | Input, internal pull-up |
| U2 pad 10 | Warm strip (left), through R3. High is on | P1.00 | PWM, about 1 kHz |
| U2 pad 8 | Bright white strip (right), through R8. High is on | P0.11 | PWM, about 1 kHz |
| U2 pad 5 | Light sensor | P0.02 (AIN0) | ADC |
| U2 pad 6 | Motion sensor, high for about 4 s per detection | P0.29 (AIN5) | Digital input, no internal pull |
| U2 pad 4 | 3.3 V from the lamp's U1 | Not connected | The module makes its own 3.3 V |

Leave the module's VCC and RAW pins unconnected.

These pins mean something else on the carrier, so the variant needs a pin
map of its own. Zephyr's board definition also gives P1.00 and P0.11 to
`i2c0`, which the variant must disable.

The 20 cm of wire is not a problem: every signal is slow, and the LED
current stays on the lamp board.

- Use 28 to 30 AWG stranded wire. Take B+ and GND from the lamp board, not
  from separate points.
- The light sensor wire is the sensitive one, because R9 is 820 k. Twist it
  with a ground wire, keep it away from the two LED wires, and fit 100 nF
  from P0.02 to GND at the module.
- R4 and R7 appear to hold the LEDs off if a wire breaks or the module is
  in reset. Not metered.
- Wrap the module in Kapton tape or heat-shrink. The case is metal.

## Power

- **Never connect both USB ports at once.** The module has its own charger
  (about 100 mA) on the same battery as the lamp's.
- **Switch inputs:** leave the internal pull-ups off. A switch held to
  ground would draw about 250 uA through one all the time (estimate). R10
  and R11 do the job: each switch pad read about 0.575 M to 3.3 V.
- **Motion sensor:** it reports nothing for a while after power is
  applied. Firmware should not act on it straight after a battery change.
- **Battery:** lithium, measured at 3.72 V. The listings disagree on its
  capacity (1800 to 2500 mAh). The pack appears to have a protection
  circuit, which Maneki requires (seen by eye on 2026-12-23, not
  tested).

### P0.13 on an unmodified module

The present firmware holds P0.13 low. On a module that still has its P0.13
pull-up that draws about 700 uA; without driving the pin low it is about
105 uA ([`power.md`](../power.md)). So either do the rework in
[`pinout.md`](../pinout.md), or build this variant without driving P0.13
low.

At 105 uA an 1800 mAh battery would last about two years (estimate). That
counts the module only.

Measured on 2026-12-23 ([`power.md`](../power.md)): the whole lamp, with
board A and its original USB diode, draws 72 to 73 uA at rest and 82 to
85 uA on average with the reports, at 3.8 V. It is the same with the
switch off or on motion. That is about 2 mAh a day. About 50 uA of it is
taken to be the diode's leak, which a low-leakage diode would remove.

### Low-battery cut-off

Below 3.4 V the present firmware switches the chip off until USB power
reaches the module or it is reset. In this lamp that is not enough:

- The battery is charged through the **lamp's** USB port, which the module
  does not see. In the bench test a module stayed off after its supply went
  back to 3.7 V. The lamp would stay dead after charging.
- Readings taken on USB power do not count towards the cut-off, but the
  module cannot tell that the lamp is charging.

So the variant has another way back: before switching off it turns the
LEDs off and arms both buttons and the switch. Pressing a button or moving
the switch starts the chip again. The motion sensor does not, or a flat
battery would be woken by everyone who walks past. If the battery is still
low, the chip switches off again after three reports.

Tested on 2026-12-23 from a bench supply ([`power.md`](../power.md)): at
3.3 V the lamp sent three reports and switched off, stayed off for
about five minutes after the supply went back to 3.8 V, and started
again on a press of the left button. Switched off, the lamp still draws
71 uA at 3.8 V and 98 uA at 3.3 V, so the battery's own protection
circuit is what protects a flat cell in the end.

## Firmware

One application with per-variant configuration, as in
[`architecture.md`](../architecture.md). Planned behaviour:

| Feature | Behaviour |
|---|---|
| Colour button | Each press steps through three settings: warm strip only, both strips, bright white strip only |
| Brightness button | Each press goes up one of five levels, then wraps to the lowest, as the original does |
| On mode | Lit until the switch is moved |
| Motion mode | When it is dark, motion turns the light on; each new movement restarts the timer |
| Off mode | LEDs off |
| Settings | Colour and brightness saved in flash |

- Read the light sensor only while the LEDs are off, so that the lamp does
  not react to its own light.
- Ignore short glitches on the motion, switch and button inputs.
- The light must work with no Neko in range. The radio only reports.

The lamp's rules are in `firmware/lib/light_policy/`, which is tested on a
PC. `firmware/app/src/light.c` connects them to the pins. Details that
the table leaves open:

- Motion counts from the moment the sensor's output goes high. The light
  stays on while it is high, and for the on-time after it goes low.
- An output that is already high at power-up is ignored until it has been
  low once, because the sensor is not reliable just after power-up.
- The light sensor is read at that moment only, with the LEDs off. Below
  `CONFIG_WHISKER_LIGHT_DARK_MILLIVOLTS` (default 1500, a first guess)
  counts as dark.
- The on-time is `CONFIG_WHISKER_LIGHT_ON_TIME_S`, default 60.
- Moving the switch from on to motion leaves the light on for one on-time.
- The buttons act only while the light is on. The five levels are 5, 15,
  35, 65 and 100 % duty at 1 kHz; "both" drives each strip at the level.
- Settings are written to flash 5 s after the last press.
- The inputs are read 20 ms after their last edge.

Build it by adding the variant's two files to the usual command
(`README.md`), and `slot.conf` for updates over Bluetooth:

```
west build -p -b promicro_nrf52840/nrf52840/uf2 maneki/firmware/app -d maneki/build/light \
  -- "-DEXTRA_CONF_FILE=light.conf;slot.conf" -DEXTRA_DTC_OVERLAY_FILE=light.overlay
```

A build made this way is signed with MCUboot's public sample key. CI
builds the same variant signed with the Whisker key and uploads it as
the `whisker-lamp` artifact: `whisker.uf2` to flash over USB and
`zephyr.signed.bin` to send over Bluetooth. A lamp's MCUboot accepts
only images signed with the key it was built with, and MCUboot itself
can only be replaced over USB. So flash the CI file before closing a
lamp, or every later update has to be a local build.

Tested on 2026-12-22 on one module in the lamp, on USB with the debug
log: the three switch positions, both buttons, motion in the dark (lit
for the movement and 60 s more), no light on motion in room light, and
settings kept across a reset. It also ran on the battery alone, with
USB unplugged. With the module's USB supply diode refitted
([`power.md`](../power.md), 2026-12-22), the module was restarted into
the bootloader over USB three times and reflashed, with and without the
debug log, and came back each time.

Two updates were sent over Bluetooth from a PC's adapter, about 1 m
away, with a bench script using `smpclient`:

| Update | Result |
|---|---|
| Debug build, 215 KB, into an empty slot | One connection, 20.9 s, 10 KB/s. Started and confirmed itself |
| Build with every report connectable, 189 KB, over the old image | Three connections. The first two dropped after about 3 s with link error 0x28 (instant passed), at 41 KB and 93 KB; each new connection carried on from there. Started and confirmed itself |

On 2026-12-23 the lamp was flashed over USB with CI's `whisker-lamp`
file from develop (f7bfea1), so its MCUboot now accepts only images
signed with the Whisker key. Two CI images were then sent over
Bluetooth, each in one connection, and each started and confirmed
itself:

| Update | Result |
|---|---|
| CI lamp build from #48, 189 KB, without partial erase | 17.1 s, 10.8 KB/s |
| CI lamp build from develop (f7bfea1), 189 KB, with partial erase | 13.7 s, 13.5 KB/s |

A locally built image was not sent afterwards, so its rejection is
expected but not seen.

The PC then connected on a report whose packet id was 1, which shows
that every report is connectable. Why the second update dropped is not
known; the first wrote to an erased slot and the second did not.

The low-battery restart was tested on 2026-12-23 (see Power above).

In this variant every report is connectable
(`CONFIG_WHISKER_CONNECT_EVERY=1`), so Neko waits a minute at most, not
four. A connectable burst that nobody connects to costs about 0.12 mC
more than a plain one ([`power.md`](../power.md), 2026-12-14), so three
more of them in four minutes add about 1.5 uA on average (calculated,
not measured).

`slot.conf` also brings pairing with out-of-band data from USB
([`downlink.md`](../downlink.md), Pairing): updates are accepted only over
an authenticated link from the paired device, and pairing needs the
module's USB port once. A lamp running an earlier build still accepts an
update from any device, so the first build with pairing can be sent the
old way; after that, pair before sending updates. Pairing has not been
tried on the lamp yet.

### Reports

The payload format does not change. [BTHome](https://bthome.io/format/)
already has objects that fit; none of these is in
[`protocol.md`](../protocol.md) or decoded by Neko yet:

| Id | Object | Use |
|---|---|---|
| 0x05 | Illuminance, 3 bytes, 0.01 lx | Needs the sensor calibrated. Probably not worth it: the sensor is at the top of its range in ordinary room light (`lamp-board.md`) |
| 0x10 | Power, on or off | Whether the LEDs are on |
| 0x1E | Light, yes or no | Whether it is above the threshold |
| 0x21 | Motion, yes or no | The motion sensor. Not 0x22 (moving), which is for the node itself being moved |

Only the state now is sent once a minute today. Reporting motion as it
happens needs the event reports that `protocol.md` lists as planned.

Switching the lamp from Neko is out of scope. It needs the downlink
proposed in [`downlink.md`](../downlink.md), whose delay of up to about
4 minutes does not suit a light switch.

### Range and updates

- The metal case will weaken the radio signal. Measure reception with the
  case closed, before choosing where the module sits.
- The module's USB port may be out of reach once it is inside. Updates
  over Bluetooth work (`slot.conf`, below) and need the paired device,
  and pairing needs USB, so pair before closing the case, or keep the
  port reachable.

## Tests before removing U2

These need the original chip working. Record the results in
[lamp-board.md](lamp-board.md).

The lamps were bought as a pair, and the second one is unmodified. The
tests still open can be done on it, so they do not hold up fitting the
module to the first lamp. Check first that its board carries the same
marking, `C010-CCT-V1.4`.

- [ ] **Tape test.** In motion mode, cover the light sensor with opaque
      tape, leave the dome clear, and walk across its view at different
      distances, with and without the tape. Much better range with the tape
      means that the light sensor limits the range, and firmware can fix
      it. Otherwise the limit is the motion sensor or its lens.
- [x] U2 pin 5 voltage, in normal room light and with the sensor covered,
      LEDs off: 3.17 V in room light, about 0.8 V covered. See
      [lamp-board.md](lamp-board.md).
- [x] U2 pin 6 voltage, sitting still and then waving: an on/off output,
      low when still and high on motion (first recorded the other way
      round; corrected from the module's log). Not active with the
      switch off while U2 was fitted.
- [x] How long pin 6 stays active after movement stops: about 4 s per
      detection, longer while movement continues.
- [x] Which switch position is on, off and motion: left is on, middle is
      off, right is motion.
- [x] Whether U2 pin 4 keeps 3.3 V in the off position: it does. The
      lamp's regulator, and whatever it feeds, runs all the time.
- [x] Which button changes the colour: the right one. The left one sets
      the brightness.
- [x] Which LED channel drives the warm strip: pad 10, through R3. Pad 8,
      through R8, drives the bright white strip.
- [x] How long the light stays on after motion: 20 s, with no dead time
      noticed before it responds again.
- [x] Whether movement while the light is on restarts the 20 s: it does.

## Order of work

1. Finish the tests above.
2. Write the firmware and test it on a bare module, with jumper wires to
   ground for the switch and buttons.
3. Disconnect the battery and USB, remove U2, and keep it.
4. Check for shorts between its pads, then wire the module.
5. Reconnect the battery and test everything before closing the case.

Steps 3 and 4 were done before the firmware, and the wiring was proved
with a bring-up test instead (`lamp-board.md`, "With the module wired
in"). The firmware was then written and tested in the lamp itself. The
case is not closed yet.

## Open questions

- How the standby current divides between the module and the lamp
  board. Only the total is measured.
- Whether the right button and the switch also wake the lamp after a
  cut-off. Only the left button was tried.
- The right dark threshold, in evening light.
- Why only a debug build dropped its connection during updates over
  Bluetooth before partial erase was switched on
  ([`downlink.md`](../downlink.md)).
- Whether the radio reaches Neko from inside the metal case.
