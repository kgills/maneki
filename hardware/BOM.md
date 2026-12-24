# Whisker bill of materials

What to buy to build one Whisker node on carrier v0.1. Quantities are per
node. The carrier's own part list comes from the schematic
(`scripts/release-hw.sh carrier` writes it as a CSV); this file adds the
parts the schematic does not hold and says what to look for when buying.

Part numbers are given only where the footprint fixes the part. Nothing
here has been bought or fitted yet, so check each part's drawing against
the footprint before ordering in quantity.

## Carrier PCB

| Item | Value |
|---|---|
| Size | 56 x 35 mm |
| Layers | 2 |
| Thickness | 1.6 mm |
| Smallest track and gap | 0.2 mm, except 0.15 mm gap at U3 |
| Smallest hole | 0.3 mm |
| Finish | Any; ENIG is easier for U2 and U3 |

Order from the gerber zip written by `scripts/release-hw.sh carrier`.

## Fitted on every carrier

| Ref | Qty | Part | Notes |
|---|---|---|---|
| U1 | 1 | Pro Micro nRF52840 module ("SuperMini" / nice!nano-compatible) | The kind measured in `docs/power.md`. Needs the rework below |
| U1 headers | 2 | 1 x 13 pin header, 2.54 mm | Usually supplied with the module |
| U2 | 1 | Sensirion SHT40-AD1B | 1.5 x 1.5 mm DFN-4; needs hot air or a hotplate. Orderable as SHT40-AD1B-R2 (Mouser 403-SHT40-AD1B-R2), cut tape. AD is I2C address 0x44, which the design expects |
| J1 | 1 | JST S2B-PH-K-S | PH 2-pin, side entry, through-hole. Mounted on the underside |
| J2, J4 | 2 | JST S2B-XH-A | XH 2-pin, side entry, through-hole |
| J3 | 1 | JST SM04B-SRSS-TB | SH 4-pin, surface mount (Qwiic / STEMMA QT) |
| BZ1 | 1 | Passive piezo sounder, 12 mm diameter, 7.6 mm pin pitch, up to 9.5 mm tall | No part chosen yet. It must be a piezo type without a built-in oscillator: a magnetic buzzer draws too much for the GPIO that drives it |
| R1 | 1 | 1 M, 0805 | Leak node value. A thermistor node needs a different value (`docs/pinout.md`) |
| R2 | 1 | 100 k, 0805 | |
| R3 | 1 | 100 R, 0805 | |
| R4, R5 | 2 | 10 k, 0805 | |
| C1, C2 | 2 | 100 nF, 0805, X7R, 10 V or more | |

J5 (Tag-Connect TC2030-NL) is a footprint only and needs no part. H1 and
H2 are plated holes for the leak-contact screws.

## Not fitted by default

| Ref | Qty | Part | Fit it for |
|---|---|---|---|
| U3 | 1 | Analog Devices ADXL367 (LGA-12) | Motion sensing |
| C3 | 1 | 100 nF, 0603 | With U3 |
| C4 | 1 | 220 nF, 0603 | With U3 |
| R6 | 1 | Bias resistor, 1206, value to suit the probe | A second thermistor probe on J4 |

## Plant moisture option

For a node that reports when a potted plant needs water. It plugs into
J3; nothing on the carrier changes (`docs/pinout.md`).

| Qty | Part | Notes |
|---|---|---|
| 1 | Adafruit STEMMA Soil Sensor, I2C capacitive (product 4026) | Supplied without a cable |
| 1 | Adafruit 4-pin JST-PH to JST-SH cable, 200 mm (product 4424) | Joins the sensor to J3 |

Not tried on this hardware, and the firmware does not read it yet.

## Module rework

Every module needs the first change; see `docs/pinout.md` and
`docs/power.md`.

| Change | Part to buy | Status |
|---|---|---|
| Remove the pull-up on P0.13 (NPR1) | None | Required. Measured |
| Replace the USB supply diode (NBD1) with a low-leakage silicon diode | 1N4148WS or BAS16J, both two-pin SOD-323 | Not yet tried. The part removed is a two-pin device marked "W5"; a three-pin SOT-23 diode does not fit. SOD-323 is estimated from a photo (body about 1.8 x 1.2 mm against the 2.54 mm pin pitch), not measured, and the original part number is not known: the vendor schematic gives no value. Fit the new diode with its cathode band the same way round as the original |

Leaving the diode position empty also works and idles at about 4 uA, but
the module's supply then sags to about 3.1 V on USB.

## Battery

| Qty | Part | Notes |
|---|---|---|
| 1 | Single-cell 3.7 V LiPo, 603040 size (about 600 mAh), **with a built-in protection circuit**, on a JST-PH 2-pin lead | The enclosure is sized for a 603040 cell |

- The protection circuit is required. Below 3.38 V the module draws about
  50 uA whatever the firmware does, and only the cell's own protection
  stops a deep discharge (`docs/power.md`).
- Lead polarity is not standardised between sellers. Check it against the
  "+" mark at J1 before plugging in.
- The module charges at about 100 mA, which suits cells of 200 mAh and up.

## Enclosure and assembly

| Qty | Part | Notes |
|---|---|---|
| 2 | M3 x 25 mm pan-head screw, stainless | These are the leak contacts |
| 4 | M3 nut, stainless | |
| - | Insulating tape | Over the top of the cell, under the board |
| - | Printed base and lid | `scripts/build-enclosure.sh` |

## Leads and probes

| Qty | Part | Notes |
|---|---|---|
| As needed | JST XHP-2 housing with SXH-001T-P0.6 crimp contacts, or ready-made XH 2-pin leads | For leak probes, thermistors and door switches on J2 and J4 |
| Optional | Tag-Connect TC2030-NL cable and a debug probe | For J5; also needs two wires soldered on the module (`docs/pinout.md`) |

## Order quantities for 10 nodes

With spares for parts that are small, cheap or easy to damage. The
optional parts are listed for all ten nodes; order fewer if only some
nodes need them.

| Part | Per node | Order |
|---|---|---|
| Carrier PCB | 1 | 10 |
| Pro Micro nRF52840 module, with headers | 1 | 10, less any already on hand |
| SHT40-AD1B | 1 | 12 |
| JST S2B-PH-K-S (J1) | 1 | 12 |
| JST S2B-XH-A (J2, J4) | 2 | 25 |
| JST SM04B-SRSS-TB (J3) | 1 | 12 |
| Passive piezo sounder (BZ1) | 1 | 12 |
| 1 M, 0805 (R1) | 1 | 20 |
| 100 k, 0805 (R2) | 1 | 20 |
| 100 R, 0805 (R3) | 1 | 20 |
| 10 k, 0805 (R4, R5) | 2 | 30 |
| 100 nF, 0805 (C1, C2) | 2 | 30 |
| BAS16 or similar, SOT-23 (module rework) | 1 | 15 |
| Protected 603040 LiPo cell, JST-PH lead | 1 | 10 |
| M3 x 25 mm pan-head screw, stainless | 2 | 25 |
| M3 nut, stainless | 4 | 50 |
| XH 2-pin lead, or XHP-2 housing with two contacts | Up to 2 | 20 |
| Optional: ADXL367, LGA-12 (U3) | 1 | 12 |
| Optional: 100 nF, 0603 (C3) | 1 | 20 |
| Optional: 220 nF, 0603 (C4) | 1 | 20 |
| Optional: bias resistor, 1206, value to suit the probe (R6) | 1 | 20 |
| Optional: Tag-Connect TC2030-NL cable | - | 1 |
| Optional: Adafruit STEMMA Soil Sensor (4026), per plant node | 1 | 1 to try, then one per plant node |
| Optional: Adafruit JST-PH to JST-SH cable (4424), per plant node | 1 | Same number as the sensors |

Buy one sounder and one cell first and test-fit them, since neither has
been checked against the board or the enclosure. The same goes for the
diode: try one on a module before reworking all ten.
