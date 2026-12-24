# Hardware changelog

Newest first. One section per release tag.

## Unreleased

- Bill of materials: the module's USB supply diode (NBD1) is a two-pin
  part, so the suggested replacement changes from a SOT-23 diode to a
  two-pin one.
- Bill of materials: orderable part number for the SHT40.

## hw-carrier-v0.1 (2026-12-09)

First carrier board sent for fabrication. Untested: no board of this
revision has been built, and the leak input has not been tried on a
breadboard. The module footprint was checked against a real module with a
1:1 paper print.

What v0.1 is:

- 56 x 35 mm, two layers, 1.6 mm, around an nRF52840 Pro Micro module.
- Leak input with two M3 screw contacts and a side-entry JST-XH connector
  (IN1); a second wake / analogue input on another (IN2).
- Onboard SHT40, Qwiic connector, buzzer, battery connector on the
  underside, and a Tag-Connect TC2030-NL debug footprint.
- Footprint for an optional ADXL367 accelerometer, not fitted.
- Enclosure: 60.8 x 39.8 x 24.9 mm floor puck for a 603040 cell. Not yet
  printed.

Changes during development, oldest first:

- Carrier: KiCad project skeleton with a placeholder 32 x 45 mm outline and
  revision silkscreen. No circuit yet.
- Library: Pro Micro nRF52840 symbol and footprint (`hardware/lib/`).
- Carrier: first-draft schematic for the leak node: module, battery
  connector, leak sense input with remote probe connector and screw
  contacts, buzzer, Qwiic connector and a second wake input.
- Carrier: first-draft layout on a 56 x 35 mm two-layer board, with a
  ground pour on the bottom layer and a copper keep-out under the module's
  antenna end. Not yet checked against a real module, battery or enclosure.
- Carrier: 10-pin SWD debug header with reset wired to the module, and two
  pads for wiring SWDIO and SWCLK from the module's underside.
- Carrier: onboard SHT40 temperature / humidity sensor with decoupling,
  on the I2C bus shared with the Qwiic connector.
- Enclosure: first-draft floor-puck enclosure (base and lid) for carrier
  v0.1 with a 603040 cell under the board. Not yet printed.
- Carrier: battery connector J1 moved to the underside of the board, next
  to the cell, so the lead no longer wraps around the board edge.
- Enclosure: the 8 mm plug bay at the USB edge is gone, shortening the
  enclosure to 39.8 mm and bringing the USB port up to the wall.
- Carrier: the 10-pin SWD header is replaced by a Tag-Connect TC2030-NL
  footprint, which needs no part.
- Carrier: footprint for an optional ADXL367 accelerometer, powered from
  a GPIO so it can stay on while the switched 3.3 V rail is off, with its
  interrupt on a wake-capable pin. Not fitted by default.
- Library: ADXL367 symbol and footprint.
- Enclosure: the lid is now held by a hook on its left edge and by the two
  leak-contact screws on the right, which pass through the lid and take a
  second nut. Ridges on the left wall hold the board's left edge down.
- Carrier: documented a thermistor build variant that reuses the leak
  input for a remote temperature probe (R1 = 100 k). No board change.
- Carrier: SWDIO and SWCLK now reach the Tag-Connect footprint through
  module pins P0.06 and P0.08, so the two debug wires are soldered on the
  module only. The separate wire pads (TP1, TP2) are removed.
- Carrier: J4 is now a second analogue input as well as a wake input.
  An optional bias resistor, R6, runs from the bias pin to J4 for a second
  thermistor probe. Not fitted by default.
- Carrier: J4 changes from a pin header to a JST-XH connector, matching J2.
  The two inputs are marked IN1 and IN2.
- Enclosure: 2.4 mm taller (27.3 mm) to give the upright input plugs room
  for their wires, which the earlier model did not allow for. The cable
  notch is widened for two leads and the screws become M3 x 30 mm.
- Carrier: J2 and J4 become side-entry connectors on the front edge,
  overhanging it so that leads plug in from outside the enclosure. The
  board is re-routed with an autorouter, with no top-layer copper under the
  module. The accelerometer footprint moves beside the module.
- Enclosure: a slot in the front wall for the two input connectors, with a
  lid tab above them. The lid comes back down (24.9 mm overall) and the
  screws return to M3 x 25 mm.
- Bill of materials for one node (`hardware/BOM.md`): carrier parts, the
  module and its rework, a protected cell, and enclosure hardware. The
  buzzer part is not chosen yet.
- Carrier: documented an optional plant moisture probe, an Adafruit
  STEMMA Soil Sensor on J3. No board change. Not tried yet.
