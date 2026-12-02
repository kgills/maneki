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
| 2 | P0.06 | - | Unused |
| 3 | P0.08 | - | Unused |
| 4 | GND | GND | |
| 5 | GND | GND | |
| 6 | P0.17 | BUZZER | Piezo buzzer drive (PWM), through R3 |
| 7 | P0.20 | - | Unused |
| 8 | P0.22 | - | Unused |
| 9 | P0.24 | - | Unused |
| 10 | P1.00 | SDA | I2C0 data, Qwiic connector J3 |
| 11 | P0.11 | SCL | I2C0 clock, Qwiic connector J3 |
| 12 | P1.04 | - | Unused |
| 13 | P1.06 | - | Unused |
| 14 | B+ | +BATT | Battery positive, from J1 |
| 15 | RAW | - | Unused |
| 16 | GND | GND | |
| 17 | RST | - | Unused |
| 18 | VCC | +3V3 | Module 3.3 V output: Qwiic supply and I2C pull-ups |
| 19 | P0.31 (AIN7) | WAKE2 | Second wake input, J4 (reed switch to GND) |
| 20 | P0.29 (AIN5) | LEAK_BIAS | Drives the leak pull-up R1 |
| 21 | P0.02 (AIN0) | LEAK_SENSE | Leak input, wake source |
| 22 | P1.15 | - | Unused |
| 23 | P1.13 | - | Unused |
| 24 | P1.11 | - | Unused |
| 25 | P0.10 | - | Unused |
| 26 | P0.09 | - | Unused |

SDA and SCL match the `i2c0` pins in Zephyr's `promicro_nrf52840` board
definition.

### Pins used on the module itself

| Pin | Function | Source |
|---|---|---|
| P0.15 | LED | Zephyr board definition |
| P0.04 (AIN2) | Battery voltage sense | nice!nano documentation |
| P0.13 | Switches the VCC (3.3 V) pin | nice!nano documentation |

### Connectors

| Ref | Part | Pin 1 | Pin 2 | Pins 3-4 |
|---|---|---|---|---|
| J1 | Battery, JST-PH 2-pin | +BATT | GND | |
| J2 | Remote leak probe, JST-XH 2-pin | LEAK_PROBE | GND | |
| J3 | Qwiic / STEMMA QT, JST-SH 4-pin | GND | +3V3 | SDA, SCL |
| J4 | Second wake input, 2.54 mm header | WAKE2 | GND | |
| H1 | M3 screw contact | LEAK_PROBE | | |
| H2 | M3 screw contact | GND | | |

J1 and J2 are deliberately different connector families so a battery
cannot be plugged into the probe input.

### Board layout notes

- Board: 56 x 35 mm, two layers. The module sits at the left edge with its
  USB connector at the top edge and its antenna end at the bottom edge.
- BUZZER, SDA and SCL cross under the module on the bottom layer, between
  the pad rows.
- The bottom layer is a ground pour. Copper is kept out of both layers
  under the last 6 mm of the module, where its antenna is.
- J1 (battery) opens at the top edge and J3 (Qwiic) at the right edge.
- H1 and H2 are at the right-hand corners, 27 mm apart.

### To verify when the board arrives

- The module pinout was taken from the nice!nano v2 pinout diagram. Clone
  boards are reported to match it, but check the silkscreen on the actual
  board before ordering a carrier.
- P0.13 polarity: the nice!nano diagram says driving it low turns VCC off;
  the text on the same page says the opposite.
- RAW differs between boards (battery or USB voltage); the carrier leaves
  it unconnected.
- Battery lead polarity is not standardised. Check the cell against J1.
