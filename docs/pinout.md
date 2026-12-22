# Whisker carrier pinout

Pin assignments per carrier PCB revision.

## Carrier v0.1 (draft, not manufactured)

Module: nRF52840 Pro Micro, nice!nano v2 compatible pinout. The module is
mounted component side up with the USB connector at the pin 1 / pin 14 end.
Footprint pads 1-13 are the left column and 14-26 the right column, both
counted from the USB end, viewed from above.

| Pad | Module pin | Net | Use |
|---|---|---|---|
| 1 | B- | GND | Battery negative |
| 2 | P0.06 | SWDIO | Debug data, to J5 pad 2. Reserved: needs a wire on the module (see J5) |
| 3 | P0.08 | SWCLK | Debug clock, to J5 pad 4. Reserved: needs a wire on the module (see J5) |
| 4 | GND | GND | |
| 5 | GND | GND | |
| 6 | P0.17 | BUZZER | Piezo buzzer drive (PWM), through R3 |
| 7 | P0.20 | - | Unused |
| 8 | P0.22 | - | Unused |
| 9 | P0.24 | - | Unused |
| 10 | P1.00 | SDA | I2C0 data: SHT40 (U2) and Qwiic connector J3 |
| 11 | P0.11 | SCL | I2C0 clock: SHT40 (U2) and Qwiic connector J3 |
| 12 | P1.04 | - | Unused |
| 13 | P1.06 | - | Unused |
| 14 | B+ | +BATT | Battery positive, from J1 |
| 15 | RAW | - | Unused |
| 16 | GND | GND | |
| 17 | RST | RESET | Reset, to debug connector J5 pad 3 |
| 18 | VCC | +3V3 | Module 3.3 V output: SHT40, Qwiic supply, I2C pull-ups, SWD reference |
| 19 | P0.31 (AIN7) | WAKE2 | J4: second wake input (reed switch to GND), or analogue input 2 when R6 is fitted |
| 20 | P0.29 (AIN5) | LEAK_BIAS | Sensor bias: drives R1, and R6 when fitted. Analogue-capable, so firmware can measure the bias voltage itself |
| 21 | P0.02 (AIN0) | LEAK_SENSE | J2: leak input and wake source, or analogue input 1 |
| 22 | P1.15 | ACCEL_PWR | Supply for the optional accelerometer (U3): drive high to power it |
| 23 | P1.13 | - | Unused |
| 24 | P1.11 | ACCEL_INT | Accelerometer INT1, wake source |
| 25 | P0.10 | - | Unused |
| 26 | P0.09 | - | Unused |

SDA and SCL match the `i2c0` pins in Zephyr's `promicro_nrf52840` board
definition.

### Pins used on the module itself

| Pin | Function | Source |
|---|---|---|
| P0.15 | LED | Zephyr board definition; module schematic |
| P0.04 (AIN2) | Battery voltage sense, not fitted | The module schematic marks the divider parts "NC". Measure the supply with the nRF52840's internal VDDH/5 ADC input instead |
| P0.13 | Enables the VCC (3.3 V) pin: high = on, low = off. Needs the module's pull-up removed (see below) | Module schematic and vendor pinout diagram |

Notes from the module's schematic (SuperMini / "Pro Micro nRF52840 V1.2"):

- The VCC pin is the output of a separate 3.3 V regulator (ME6217), fed
  from the battery/USB rail and enabled by P0.13. The schematic shows a
  10 M pull-up, so it is on by default. It is not the nRF52840's own supply.
- Anything powered from VCC loses power when P0.13 is driven low. A part
  that must stay on while the node sleeps, such as an accelerometer
  waiting for motion, needs a different supply or VCC left on.
- **Required module modification: remove the P0.13 pull-up** (NPR1 on the
  module schematic, an 0201 resistor next to the regulator's enable pin).
  As supplied, holding P0.13 low costs 600 uA on both modules measured,
  which fits a pull-up of a few kilohms rather than 10 M. With it removed,
  switching VCC off saves the regulator's 50 uA (`docs/power.md`).
- The firmware drives P0.13 at all times. Without the pull-up the
  regulator's enable pin floats during reset and in the bootloader, so VCC
  is undefined then.
- On an unmodified module the firmware still works, but idles at about
  700 uA instead of about 50 uA.
- The diode from USB VBUS to the chip's supply rail (NBD1 on the module
  schematic) leaks about 50 uA backwards when the module runs from the
  battery. Removing it brought the idle current of one module from 51 uA
  to under 4 uA (`docs/power.md`). With it removed, USB flashing and
  running from USB still work, but the chip's supply on USB is about
  0.8 V lower, so the reported supply voltage reads low while plugged in.
  Charging still works.
- **Do not leave the diode position empty.** Without it the chip's 3.3 V
  rail has no headroom on USB, and a restart asked for by the firmware
  browns the chip out. The firmware then restarts without end after
  every flash, and the restart into the bootloader fails
  (`docs/power.md`, 2026-12-22). The plan is a low-leakage silicon diode
  in that position. Until one is chosen and measured, board A has its
  original diode back, with its 50 uA leak.
- The LED colours are swapped relative to the module schematic: the
  charge indicator is blue and the user LED on P0.15 is red.
- The charger is a TP4054 set to about 100 mA; the BOOST jumper raises it.
- The debug pads on the underside are labelled VDD, DIO, CLK and GND.
- P1.01, P1.02 and P1.07 are on three extra holes inside the pin rows.

### Connectors

| Ref | Part | Pin 1 | Pin 2 | Pins 3-4 |
|---|---|---|---|---|
| J1 | Battery, JST-PH 2-pin | +BATT | GND | Fit a cell with a built-in protection circuit (`power.md`, low battery) |
| J2 | First input (leak probe or analogue), JST-XH 2-pin side entry, silkscreen "IN1" | LEAK_PROBE | GND | |
| J3 | Qwiic / STEMMA QT, JST-SH 4-pin | GND | +3V3 | SDA, SCL |
| J4 | Second input (wake or analogue), JST-XH 2-pin side entry, silkscreen "IN2" | WAKE2 | GND | |
| H1 | M3 screw contact | LEAK_PROBE | | |
| H2 | M3 screw contact | GND | | |

J2 and J4 are the same connector, so one kind of 2-pin JST-XH lead serves
leak probes, thermistors and door switches. Swapping the two plugs cannot
damage anything; the reading just appears on the other input. The battery
connector J1 is a different family (JST-PH), so a battery cannot be
plugged into an input.

J2 and J4 lie flat on the front edge of the board and overhang it by
2.7 mm, so their mouths pass through the enclosure wall and leads plug in
from outside.

### Analogue inputs (thermistor probes and other resistive sensors)

The carrier has two analogue inputs. Both are ratiometric dividers driven
from one bias pin, so a node built this way measures up to two probes
instead of sensing leaks. No connector or pin changes are needed, only
resistor values.

| Input | Connector | ADC pin | Bias resistor | Other parts |
|---|---|---|---|---|
| 1 | J2 (also H1 / H2) | P0.02, AIN0 | R1 | 100 k (R2) in series with the ADC pin and 100 nF (C1) to ground |
| 2 | J4 | P0.31, AIN7 | R6, not fitted by default | None |

The probe connects between the connector's pin 1 and GND. LEAK_BIAS
(P0.29) drives the top of each bias resistor.

| Build | R1 | R6 | J2 | J4 |
|---|---|---|---|---|
| Leak node | 1 M | Not fitted | Leak probe or rope | Door switch, or unused |
| One probe (freezer) | To suit the probe | Not fitted | Thermistor | Door switch, or unused |
| Two probes (BBQ) | To suit the probe | To suit the probe | Thermistor | Thermistor |

J4 with R6 left out is also a plain analogue input for a sensor that
produces its own voltage between 0 V and the supply.

#### Choosing the bias resistor

Pick a value near the probe's resistance in the middle of the range you
care about; the reading is most sensitive there. The tables are calculated
from the B-parameter equation, not measured. Real probes follow it less
well at high temperatures, so calibrate against the probe maker's table.

Freezer probe, 10 k at 25 C, B = 3950, with a 100 k bias resistor:

| Temperature | Thermistor | Reading (fraction of bias) |
|---|---|---|
| -30 C | 200 k | 0.67 |
| -20 C | 105 k | 0.51 |
| -10 C | 58 k | 0.37 |
| 0 C | 34 k | 0.25 |
| 25 C | 10 k | 0.09 |

High-temperature (BBQ) probe, assuming 100 k at 25 C and B = 3950. Check
your probe: brands differ.

| Temperature | Thermistor | Reading with 10 k | Reading with 2.2 k |
|---|---|---|---|
| 25 C | 100 k | 0.91 | 0.98 |
| 60 C | 25 k | 0.71 | 0.92 |
| 100 C | 7.0 k | 0.41 | 0.76 |
| 150 C | 2.0 k | 0.17 | 0.48 |
| 200 C | 750 R | 0.07 | 0.25 |
| 250 C | 340 R | 0.03 | 0.13 |
| 300 C | 170 R | 0.02 | 0.07 |

So 10 k suits a meat probe (40 to 100 C) and about 2.2 k suits a pit probe
(100 to 300 C).

#### Firmware rules

- Drive LEAK_BIAS high only while taking a reading, then low again.
- Measure the bias voltage on AIN5 in the same pass and divide by it. A
  low-value bias resistor draws a milliamp or more through the GPIO, whose
  output then sags below the supply; dividing by the measured bias removes
  that error. Use the pin's high-drive setting.
- Input 1: wait for C1 to settle through R2 before sampling (time constant
  about 10 ms) and use a long ADC acquisition time.
- Do not use an input as a wake source while a thermistor is on it.

#### Limits

- A node cannot sense leaks and read a thermistor on input 1 at the same
  time.
- Both inputs share one bias pin. A leak node holds the bias high all the
  time, so a thermistor on J4 of a leak node would draw current
  continuously.
- Two inputs is the most this carrier offers. The module brings out three
  analogue-capable pins and the third is the bias pin. More channels need
  an I2C ADC on the Qwiic connector.
- Input 2 has no filter or series resistor. Keep its wiring short, or
  average several samples.
- Keep the node itself away from heat. The probe is rated for a grill; the
  battery and a PLA enclosure are not.

### I2C devices

| Device | Address | Notes |
|---|---|---|
| U2, SHT40-AD1B temperature / humidity | 0x44 | Onboard, with 100 nF decoupling (C2) |
| U3, ADXL367 accelerometer (optional) | Set by ASEL, which is tied to GND; confirm the value in the datasheet | Not fitted by default, with C3 (100 nF) and C4 (220 nF) |
| J3, Qwiic connector | - | External sensors; avoid a second device at 0x44 |
| Plant moisture probe on J3 (optional) | 0x36 | Adafruit STEMMA Soil Sensor, see below |

U2 and J3 run from +3V3, the module's VCC pin, which the module switches
with P0.13. The bus has 10 k pull-ups (R4, R5) to +3V3 on the carrier.

U3 is powered from a GPIO, ACCEL_PWR (P1.15), not from +3V3, so that it
can stay on and wake the node on motion while +3V3 is switched off. Its
pins, from datasheet Rev. B: SCLK and ASEL tied to GND for I2C, ADC_IN
tied to GND, INT2 unconnected, VS and VDDIO joined, 220 nF on VREG_OUT.

Firmware rules for U3:

- Drive ACCEL_PWR high before turning +3V3 on, and keep it high while
  +3V3 is on. Otherwise the bus pull-ups feed the unpowered part through
  its SDA and SCL pins.
- The GPIO level must match +3V3. The nRF52840's I/O voltage is set by its
  REGOUT0 setting; it must be 3.3 V, or the pull-ups to +3V3 exceed the
  pin ratings of both the MCU and U3.

### Plant moisture probe (optional)

A node can report soil moisture with an Adafruit STEMMA Soil Sensor
(product 4026) plugged into J3. It is a capacitive probe with its own
microcontroller, read over I2C. No board change is needed.

- Cable: the sensor has a 4-pin JST-PH socket, J3 is JST-SH. Use
  Adafruit's JST-PH to JST-SH cable (product 4424, 200 mm).
- Address 0x36 by default; solder jumpers on the sensor select 0x36 to
  0x39. It does not clash with U2 at 0x44.
- Supply 3 to 5 V. It runs from +3V3, so it is off whenever the firmware
  switches +3V3 off and draws nothing between readings.
- The moisture reading is a count from about 200 (very dry) to 2000 (very
  wet), from the maker's guide. It needs calibrating per pot and soil.
- The cable leaves through the enclosure's Qwiic opening.

Not tried on this hardware, and the firmware has no driver for it yet.
Not known: its current while on, and how long it needs after power-up
before a reading is valid. Both decide what a reading costs the battery;
measure them and record the result in `docs/power.md`.

### SWD debug connector (J5)

A Tag-Connect TC2030-NL footprint: six pads and three alignment holes, with
no part fitted. It takes a TC2030-NL cable (the version without legs).

| Pad | Signal | Connected to |
|---|---|---|
| 1 | VTref | +3V3 |
| 2 | SWDIO | Module P0.06 (pad 2) |
| 3 | nRESET | Module RST (pad 17) |
| 4 | SWCLK | Module P0.08 (pad 3) |
| 5 | GND | GND |
| 6 | SWO | Not connected |

The nRF52840's SWDIO and SWCLK are not on the module's pin rows; they are
pads on its underside, labelled DIO and CLK. To use J5, solder two wires on
the module itself before mounting it:

| From (underside pad) | To (module pin hole) |
|---|---|
| DIO | P0.06 |
| CLK | P0.08 |

The debug signals then reach the carrier through the module's ordinary
pins, and the carrier routes them to J5. No wires run between the boards.

Consequences:

- P0.06 and P0.08 are tied to the debug lines on a wired module. Firmware
  must leave both pins unconfigured (disconnected inputs), or it will
  fight the debug probe.
- These are the pins the module's schematic labels TXD and RXD, so there
  is no wired UART console. Use the USB serial port of a debug build
  (`debug.conf`), or RTT through the debug probe.
- Not verified: that the module's USB bootloader leaves P0.06 and P0.08
  undriven.
- A module without the two wires works normally; J5 then only carries
  reset, 3.3 V and ground.

### Board layout notes

- Board: 56 x 35 mm, two layers. The module sits at the left edge with its
  USB connector at the top edge and its antenna end at the bottom edge.
- Copper is kept out of both layers under the last 6 mm of the module,
  where its antenna is. The top layer carries no tracks or vias anywhere
  under the module, because its underside has bare pads; signals from the
  module's left-hand pins cross on the bottom layer.
- The bottom layer is a ground pour. It is kept away from the SHT40.
- J2 and J4 (inputs) are side by side on the front edge, overhanging it.
  J3 (Qwiic) opens at the right edge. J5 (Tag-Connect) is near the top
  edge, to the left of H2.
- J1 (battery) is on the underside of the board at the right-hand end,
  between H1 and H2, opening towards H2. Its two pins are soldered from the
  top, where the silkscreen marks "+" and "BATT under".
- U2 (SHT40) is at the front edge next to H1. U3 (ADXL367, optional) and
  its capacitors are beside the module near the top. Its pads are 0.17 mm
  apart, so that footprint uses a 0.15 mm clearance.
- H1 and H2 are at the right-hand corners, 27 mm apart.
- One top-layer track (SWDIO) runs along the top edge of the board, just
  outside the module's outline and under the overhang of its USB
  connector.

How the board was routed: the parts were placed by script and the tracks
by Freerouting 2.6.0, an autorouter, from KiCad's Specctra export. Five
connections at the SHT40 were then routed by hand, because that footprint
has a built-in no-copper area the autorouter cannot pass. To re-route
after a placement change: remove the tracks and the ground pour, export a
Specctra DSN file, run Freerouting on it, import the session file it
writes, restore the pour and run `scripts/release-hw.sh carrier`. The
project file sets the "silkscreen clipped by board edge" check to ignore,
because the overhanging connectors' outlines cross the edge on purpose.

### To verify when the board arrives

- The module pinout matches the vendor's schematic and pinout diagram for
  this board, pin for pin. It has still not been checked against the
  physical board: confirm the silkscreen and the 15.24 mm row spacing
  before ordering a carrier.
- RAW is the battery rail on this board; the carrier leaves it
  unconnected.
- The VCC regulator's quiescent current, which decides whether VCC can
  stay on during sleep.
- Battery lead polarity is not standardised. Check the cell against J1.
