# Light: a Whisker inside a motion-activated lamp

Status: plan. The lamp board has been traced and partly metered. No firmware
is written, no module is wired in, and the pin choices have not been tried
on hardware.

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
| Motion range | Only if the light sensor is what limits it, or if the motion sensor sends raw readings. See the tape test below |

## Wiring

The module is the same kind as in [`pinout.md`](../pinout.md): an nRF52840
Pro Micro ("SuperMini"). It fits in the lamp's case, about 20 cm from the
lamp board. The original chip, U2, is removed and the module is wired to
its empty pads. With U2 still fitted, both chips would drive the same nets.

| Lamp pad | Signal | Module pin | Firmware setup |
|---|---|---|---|
| B+ | Battery positive | B+ | - |
| U2 pad 11, or B- | Ground | GND | - |
| U2 pad 1 | Switch, right position | P0.17 | Input, low when selected, no internal pull-up |
| U2 pad 3 | Switch, left position | P0.20 | Input, low when selected, no internal pull-up |
| U2 pad 14 | Left button | P0.22 | Input, internal pull-up |
| U2 pad 13 | Right button | P0.24 | Input, internal pull-up |
| U2 pad 10 | LED channel through R3 | P1.00 | PWM, about 1 kHz |
| U2 pad 8 | LED channel through R8 | P0.11 | PWM, about 1 kHz |
| U2 pad 5 | Light sensor | P0.02 (AIN0) | ADC |
| U2 pad 6 | Motion sensor | P0.29 (AIN5) | Input; analogue-capable in case it sends raw readings |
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
  and R11 (1 M) should do the job; confirm that they go to 3.3 V.
- **Battery:** lithium, measured at 3.72 V. The listings disagree on its
  capacity (1800 to 2500 mAh). Whether it has a protection circuit is not
  known, and Maneki requires one.

### P0.13 on an unmodified module

The present firmware holds P0.13 low. On a module that still has its P0.13
pull-up that draws about 700 uA; without driving the pin low it is about
105 uA ([`power.md`](../power.md)). So either do the rework in
[`pinout.md`](../pinout.md), or build this variant without driving P0.13
low.

At 105 uA an 1800 mAh battery would last about two years (estimate). That
counts the module only. The lamp's regulator and motion sensor draw more,
and have not been measured.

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
low, the chip switches off again after three reports. Not yet tested on a
low battery.

## Firmware

One application with per-variant configuration, as in
[`architecture.md`](../architecture.md). Planned behaviour:

| Feature | Behaviour |
|---|---|
| Colour button | Each press steps through the three colours |
| Brightness button | Each press steps through five levels, then wraps |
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

The PC then connected on a report whose packet id was 1, which shows
that every report is connectable. Why the second update dropped is not
known; the first wrote to an erased slot and the second did not.

Not tested: the low-battery restart.

In this variant every report is connectable
(`CONFIG_WHISKER_CONNECT_EVERY=1`), so Neko waits a minute at most, not
four. A connectable burst that nobody connects to costs about 0.12 mC
more than a plain one ([`power.md`](../power.md), 2026-12-14), so three
more of them in four minutes add about 1.5 uA on average (calculated,
not measured).

`slot.conf` is still a bench prototype: anyone in range can connect and
send an image, though MCUboot only starts one with the right signature.

### Reports

The payload format does not change. [BTHome](https://bthome.io/format/)
already has objects that fit; none of these is in
[`protocol.md`](../protocol.md) or decoded by Neko yet:

| Id | Object | Use |
|---|---|---|
| 0x05 | Illuminance, 3 bytes, 0.01 lx | Needs the sensor calibrated |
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
- The module's USB port may be out of reach once it is inside. Until there
  are wireless updates, keep the port reachable or expect to open the case.

## Tests before removing U2

These need the original chip working. Record the results in
[lamp-board.md](lamp-board.md).

- [ ] **Tape test.** In motion mode, cover the light sensor with opaque
      tape, leave the dome clear, and walk across its view at different
      distances, with and without the tape. Much better range with the tape
      means that the light sensor limits the range, and firmware can fix
      it. Otherwise the limit is the motion sensor or its lens.
- [ ] U2 pin 5 voltage, in normal room light and with the sensor covered,
      LEDs off.
- [ ] U2 pin 6 voltage, sitting still and then waving, and how long it
      stays high. A clean 0 to 3 V step suggests an on/off sensor, whose
      sensitivity firmware cannot change.
- [ ] Which switch position is on, off and motion, and whether U2 pin 4
      keeps 3.3 V in the off position.
- [ ] Which button changes the colour.
- [ ] How long the light stays on after motion.

## Order of work

1. Finish the tests above.
2. Write the firmware and test it on a bare module, with jumper wires to
   ground for the switch and buttons.
3. Disconnect the battery and USB, remove U2, and keep it.
4. Check for shorts between its pads, then wire the module.
5. Reconnect the battery and test everything before closing the case.

## Open questions

- Standby current of the lamp board without U2.
- How the node wakes after the low-battery cut-off.
- Whether the battery has a protection circuit.
- Whether R10 and R11 are pull-ups to 3.3 V.
- How to update the firmware once the case is closed.
- Whether the radio reaches Neko from inside the metal case.
