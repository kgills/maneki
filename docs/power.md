# Power measurements

Measured board-level current per mode, with board, firmware version, supply
voltage and measurement method recorded for each entry.

## 2026-12-08: bare module, idle current

- Boards: two Pro Micro nRF52840 modules ("SuperMini" style), no carrier.
  The first three rows are board A only; the diagnostic rows were run on
  both boards.
- Supply: bench supply at 3.7 V into B+ and B-, USB unplugged.
- Method: Keithley DMM7510 in series with B+, digitizing current on the
  100 mA range at 2 to 5 kS/s. Each figure is the level held for at least
  15 s. One run each, room temperature.

| Firmware | State | Board A | Board B |
|---|---|---|---|
| 0.1.0 as first written (USB serial console, logging, UART0 on) | Idle between reports | 1.99 mA | - |
| 0.1.0 with UART0, USB console and logging off | Idle between reports | 105 uA | - |
| Same | Average over one 61.5 s report cycle | 109 uA | - |
| Diagnostic build | Idle, Bluetooth enabled | 105 uA | 106 uA |
| Diagnostic build | Chip in System OFF | 102 uA | 104 uA |
| Diagnostic build | Idle, P0.13 driven high | 148 uA | 147 uA |
| Diagnostic build | Idle, P0.13 driven low | 703 uA | 703 uA |

One advertising burst (1.5 s, 0 dBm) adds about 0.24 mC above the idle
level and peaks at 13.3 mA, which is about 4 uA averaged over a cycle.

What this shows:

- The serial console was the whole firmware problem. With it off, the chip
  itself accounts for about 3 uA of the idle current; taking a reading,
  enabling Bluetooth and sending a burst leave the idle level unchanged.
- Both boards behave the same, so this is the module design and not one
  faulty part.
- The other 102 to 104 uA flows with the chip in System OFF, so it is drawn by
  the module's other parts and firmware cannot remove it. The 3.3 V
  regulator for the VCC pin, which is on by default, is the likely main
  consumer. Not confirmed.
- Driving P0.13 low to switch that regulator off costs 600 uA instead of
  saving anything. That fits a pull-up of about 6 k on the pin rather than
  the 10 M in the module's schematic. The resistor has not been measured.
- At 109 uA a 1000 mAh cell lasts about a year, before self-discharge.

## 2026-12-08: board A with the P0.13 pull-up removed

Same board A, supply and method as above, after removing the pull-up
resistor between VDDH and the 3.3 V regulator's enable pin (NPR1 on the
module schematic). Diagnostic build, one run.

| State | Current |
|---|---|
| Idle, P0.13 not driven (enable pin floating) | 51 uA |
| Idle, P0.13 driven high (regulator on) | 101 uA |
| Idle, P0.13 driven low (regulator off) | 51 uA |
| Idle, Bluetooth enabled, P0.13 not driven | 51 uA |
| Chip in System OFF, P0.13 not driven | 51 uA |

What this shows:

- The 600 uA penalty for driving P0.13 low is gone, so the removed
  resistor was the cause.
- The 3.3 V regulator draws about 50 uA when on. With it off the module's
  floor is 51 uA.
- With the pull-up gone the floating enable pin read as "off" in this run.
  That is not guaranteed; firmware should drive P0.13 either way.
- The remaining 51 uA still flows with the chip in System OFF. Its source
  has not been found.

## 2026-12-08: firmware holding VCC off, board A with the pull-up removed

Same board A, supply and method. Firmware 0.1.0 with the serial console
off and P0.13 held low, cold boot on the bench supply, four report cycles.

| State | Current |
|---|---|
| Idle between reports | 51.5 uA |
| Average over two full 61.5 s report cycles | 57.6 uA |

Each burst adds about 0.24 mC above the idle level and peaks at 11.7 mA.
At 57.6 uA a 1000 mAh cell lasts about two years, before self-discharge.

Where the remaining idle current goes is only partly known. With the board
on the bench supply and USB unplugged, the USB VBUS net sits at about
1.4 V, so about 14 uA leaks from the battery rail into VBUS and through
the module's 100 k resistor to ground. The rest has not been traced.
