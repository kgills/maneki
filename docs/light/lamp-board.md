# The lamp and its board

Reference for the [light variant](README.md). Directions assume the front of
the board facing you with USB at the top.

"Confirmed" means checked with a meter by the owner on 2026-12-16. "Photo"
means a trace was followed by eye in the
[board photos](https://github.com/kgills/light-rebuild/tree/544a385f0add9e70b76e7263e926d64e14cc152b/photos)
and still needs checking.

## Product

A 14.7-inch rechargeable under-cabinet light with a motion sensor, three
colour temperatures, five brightness levels and a magnetic mount, sold in
pairs.

| | |
|---|---|
| Brand | MCGOR |
| Model | Probably GLS-C010; check the label |
| Board marking | `C010-CCT-V1.4` |
| Listing | <https://www.amazon.com/dp/B0FWR635X9> |

Published values, mostly from search summaries for related MCGOR models:

| Item | Published | Measured |
|---|---|---|
| On-time after motion | About 20 s | 20 s (timed by the owner, 2026-12-21). Movement while it is lit restarts the 20 s. It responded to movement again straight after going out, with no dead time noticed |
| Ambient light | Turns on only in low light | Not yet |
| Detection range | 120 degrees, 10 ft | Not yet; the owner has to be quite close |
| Battery | 1800, 2200 or 2500 mAh | Capacity not yet; 3.72 V at B+ |

No schematic, teardown or FCC filing was found for this model.

## Controls

The slide switch has three modes: on, off and motion. It signals by
connecting a pin to ground (confirmed). The modes were observed by the
owner on 2026-12-21 with U2 fitted, USB at the top:

| Position | U2 pin 1 | U2 pin 3 | Mode |
|---|---|---|---|
| Left | Open | Ground | On |
| Middle | Open | Open | Off |
| Right | Ground | Open | Motion |

The left button sets the brightness: each press goes up one of five
levels, then wraps to the lowest. The right button changes the colour.
Both observed on 2026-12-21. Both connect to ground while pressed
(confirmed): left is U2 pin 14, right is U2 pin 13.

The lamp has two LED strips along its body: the left one is warm white and
the right one is bright (cool) white. The colour button steps through
three settings by choosing which strips are lit:

| Press | Left strip (warm) | Right strip (bright white) |
|---|---|---|
| First | On | Off |
| Second | On | On |
| Third | Off | On |

U2 pad 10 (through R3) drives the warm strip and pad 8 (through R8) the
bright white strip (below). Whether the brightness of each strip changes
in the middle setting has not been checked.

## Partial schematic

![Partial schematic of the lamp board](partial-schematic.svg)

Solid black lines were seen in the photos or metered; dashed orange lines
are inferred. Edit `draw.py` and run it to regenerate the drawing.

- **Light sensor:** LS appears to run from 3.3 V to U2 pin 5, with R9
  (820 k) from there to ground. Brighter light should then raise the
  voltage.
- **Charging does not involve U2:** U3 is wired like a TP4056 charger and
  drives the two indicator LEDs itself.
- **The on-time is set by U2:** no external timing parts were seen. The
  motion sensor could add a fixed pulse of its own.

## Light sensor readings

U2 pin 5 to ground, metered by the owner on 2026-12-21 with U2 fitted. A
10 M meter on this net (820 k to ground) reads about 8 % low.

| Switch | Condition | Pin 5 |
|---|---|---|
| Off | Any | 3.3 V |
| On or motion | Sensor covered, LEDs off | About 0.8 V |
| On or motion | Sensor covered, LEDs lit | About 2.4 V |
| On | Uncovered, LEDs lit, room light | 3.17 V |
| On | Sensor covered, LEDs lit | 1.33 V |
| Motion | Uncovered, LEDs off, room light | 3.17 V |

- With the switch off the pin sits at 3.3 V whatever the light. The
  likely reason is that U2 holds the pin high while the lamp is off; not
  confirmed. The pin follows the light in the on position, and was first
  reported to in the motion position too. Which position the two
  readings above were taken in is not certain.
- The reading rose from 0.8 to 2.4 V when the LEDs came on with the
  sensor still covered. Either the lamp's own light reaches the sensor
  past the cover, or U2 does something to the pin while the LEDs are
  lit. Not separated yet.
- Uncovered in room light the pin reads 3.17 V with the LEDs off and
  the same with them lit. That is within about 0.1 V of the rail, so
  ordinary room light alone drives the sensor to the top of its range.
  With 820 k below it, all of its range is in dim light. It can tell
  dark from not dark, but not how bright a lit room is.
- The covered readings differ from one try to the next (0.8, 1.33 and
  2.4 V). How well the cover blocks the light, and the brightness level
  set, were not controlled.
- Not yet read: a dark room, and the level at which the lamp starts to
  respond to motion.

## Motion sensor readings

U2 pin 6 to ground, metered by the owner on 2026-12-21 with U2 fitted.

- The output is digital and active low: high with nothing moving, low
  while motion is detected. No in-between levels were seen, so the
  sensor decides for itself what counts as motion.
- With the switch off the pin does not respond to motion. Pin 5 is held
  at 3.3 V in the same position, so the likely reason is the same: U2
  drives both pins itself while the lamp is off. Both sensors work with
  U2 removed (below), which fits.
- Not timed: how long the output stays low after movement stops.
- **Superseded.** With the module wired in (below) the output is active
  high: low with nothing moving, high for about 4 s per detection. Why
  the meter reading came out the other way round is not known.

## With U2 removed

U2 was removed with hot air on 2026-12-21 and kept. Readings on its empty
pads, by the owner:

| Pads | Condition | Reading |
|---|---|---|
| 1 to 4 | Battery disconnected | About 0.575 M |
| 3 to 4 | Battery disconnected | About 0.575 M |

- Both switch pads are pulled up to the 3.3 V pad, and equally. That
  confirms R10 and R11 as the switch pull-ups.
- The value is not the 1 M listed for them below, which was read from a
  photo. 0.575 M is close to 560 k (marking `564`). The markings on R10
  and R11 have not been read again. Resistance read in circuit can also
  be lowered by other parts on the same nets.

With the battery reconnected and USB unplugged:

| Pad | Result |
|---|---|
| 4 | 3.3 V |
| 5 | Swings with the light on the sensor, so the light sensor works without U2 |
| 6 | Swings the full range, 0 to 3.3 V, with motion, so the motion sensor works without U2. It stayed high for the first minutes after the battery was reconnected; taken to be the sensor's settling time after power-up, not timed |
| 1 | About 3 V with the switch in the middle; 0 V with it on the right |
| 3 | About 3 V with the switch in the middle; 0 V with it on the left |
| 14 | Left button: 0 V while pressed. A small voltage when not pressed, so the pad has no pull-up on the board |
| 13 | Right button: 0 V while pressed, a small voltage when not, as for pad 14 |
| 8 | 3.3 V on the pad lights the bright white strip (right) |
| 10 | 3.3 V on the pad lights the warm strip (left) |

The switch works as traced, and the unselected level is a valid high for
the module's inputs. About 3 V is what a pull-up of 0.575 M to 3.3 V
gives on a 10 M meter.

## With the module wired in

A module (board A, with the USB diode and the P0.13 pull-up removed) was
wired to U2's pads on 2026-12-22, following the table in `README.md`. A
bring-up test firmware, not kept in this repository, read every input
over USB serial and drove the two strips at 1 kHz PWM. The lamp ran from
its own battery with USB connected.

| Function | Module pin | Result |
|---|---|---|
| Switch | P0.20, P0.17 | Read on, off and motion correctly, with the board's pull-ups alone |
| Left button | P0.22 | Each press seen once, with the chip's internal pull-up |
| Right button | P0.24 | Each press seen, with the internal pull-up, after a bad joint at the module was resoldered |
| Warm strip | P1.00 | Off at 0 %; stepped 2, 10, 40 and 100 % |
| White strip | P0.11 | Changed with the right button: warm, both, white |
| Light sensor | P0.02 | About 3.2 V uncovered, down to 1.59 V covered, read by the ADC with 100 nF to ground at the pin |
| Motion sensor | P0.29 | Low when still, high for about 4 s per detection, no pull |

- Both strips stayed dark when the firmware started, so a high level on
  the pad lights a strip and a low level turns it off.
- The ADC reading uncovered agrees with the 3.17 V read by meter with U2
  fitted.
- The motion output is active high. With a mouse pad over the sensor it
  stayed low for more than a minute. Each detection gives a high pulse
  of 3.7 to 4.0 s; continued movement stretches it (8 to 24 s seen).
- Under the mouse pad the light sensor read 51 to 75 mV, so its range
  is nearly the whole 0 to 3.3 V. A hand over it only reached 1.6 V.
- Not yet checked: the current drawn.

## U2 pin map

| Pin | Board connection | Status |
|---|---|---|
| 1 | Slide switch, grounded in the right position (motion) | Confirmed |
| 1 | R10 | Photo |
| 2 | R12, 1 M to 3.3 V | Photo |
| 3 | Slide switch, grounded in the left position (on) | Confirmed |
| 4 | Supply, 3.3 V. Stays at 3.3 V in all three switch positions, off included (metered 2026-12-21) | Confirmed |
| 5 | R9, 820 k to ground | Confirmed |
| 5 | Light sensor LS | Photo |
| 6 | Motion sensor output. Digital: low when idle, high for about 4 s per detection (logged through the module 2026-12-22; the meter reading of 2026-12-21 had it the other way round). Did not change with the switch off while U2 was fitted | Confirmed |
| 7, 9, 12 | No trace seen | - |
| 8 | R8, probably the Q1 gate resistor. Bright white strip | Confirmed to R8 |
| 10 | R3, probably the Q2 gate resistor. Warm strip | Confirmed to R3 |
| 11 | Ground | Confirmed |
| 13 | Right button (colour) | Confirmed |
| 14 | Left button (brightness) | Confirmed |

With the battery disconnected, B+ to B- measured 138 k: no short.

## Other parts

| Ref | Marking | Likely role |
|---|---|---|
| U1 | HT33 | 3.3 V regulator |
| U3 | HX-001, SOP-8 | Battery charger |
| R2 | 821 (820 R) | Sets the charge current |
| Q1, Q2 | 3400 | N-channel MOSFETs, one per LED strip |
| PIR can | HX-001 | Motion sensor, three legs |
| LS | - | Ambient light sensor |
| R3, R8 | 471 (470 R) | Gate resistors for Q2 and Q1 |
| R4, R7 | 513 (51 k) | Pull resistors for Q2 and Q1 |
| R9 | 824 (820 k) | Light sensor divider |
| R10, R11 | 1 M | Switch pull-ups |
| R12 | 105 (1 M) | U2 pin 2 to pin 4 |

## The original chip

U2 is an unmarked 14-pin SOP. The best match is a Padauk PMS154C, which can
be programmed once, or a PFS154, which can be reprogrammed. This is
inferred from the supply pins (4 and 11), the two PWM outputs and the
board's function; it is not confirmed. Its firmware cannot be changed in
practice, which is why the variant replaces it.

The candidates compared and the options not taken are in light-rebuild:
[U2 identification](https://github.com/kgills/light-rebuild/blob/544a385f0add9e70b76e7263e926d64e14cc152b/docs/u2-microcontroller.md)
and [other options](https://github.com/kgills/light-rebuild/blob/544a385f0add9e70b76e7263e926d64e14cc152b/docs/modification-plan.md).

## Sources

- Padauk datasheets:
  [PFS154](https://www.padauk.com.cn/upload/doc/PFS154%20datasheet_EN_V107_20240912.pdf),
  [PMS154C](https://www.padauk.com.cn/upload/doc/PMS154C%20datasheet_EN_V107_20240910.pdf)
- [Manual for a related 14.7-inch MCGOR light](https://manuals.plus/asin/B0CSJQMVYZ)
- [Module listing](https://www.amazon.com/dp/B0GSZ4HCH4): the nRF52840 Pro
  Micro boards bought for this
