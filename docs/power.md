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

## 2026-12-08: board A with the USB supply diode also removed

Same board A, supply, firmware and method, after also removing the diode
between the USB VBUS net and the chip's supply rail (NBD1 on the module
schematic). Idle was digitized on the 100 uA range at 1 kS/s for 75 s;
bursts and the cycle were measured on the 100 mA range as before. The
board kept running through a burst on the 100 uA range.

| State | Current |
|---|---|
| Idle between reports, mean | 3.7 uA |
| Idle between reports, level between the chip's regulator pulses | 1.2 uA |
| Average over a 61.5 s report cycle (idle mean plus burst charge) | about 7.6 uA |

What this shows:

- The diode's reverse leakage was the source of the whole remaining
  51 uA floor, not only the 14 uA seen in the 100 k resistor: the leak
  held VBUS at 1.4 V, and the parts on VBUS drew the rest.
- The idle current has pulses of about 27 uA for 2 ms every 14 ms. They
  average 2.4 uA and are included in the 3.7 uA mean. They look like the
  chip's own regulator topping up in its low-power mode. Not confirmed.
- A burst still adds 0.24 mC, so the radio is now about half of the
  average. At 7.6 uA a 1000 mAh cell would last longer than its shelf
  life.
- USB still works with the diode removed, with no battery fitted: the
  bootloader enumerates, a UF2 flashes, and the firmware runs and reports.
  The chip is then fed through the charger and the switch-over
  transistor's body diode, and the firmware reports a supply of 3.36 to
  3.47 V on USB instead of 4.25 V.

### Battery and charging check, diode removed

Board A with an 18650 cell (2200 mAh, at 3.78 V) on B+ and B-, DMM7510 in
series with the cell on the 1 A range, firmware as above.

| Phase | Cell current | Reported supply |
|---|---|---|
| Battery only | 3.8 uA out | 3780 mV |
| USB plugged in, 230 s | 113.6 mA in, steady | 3210 to 3220 mV |
| Battery only again | 4.4 uA out | 3790 mV |

- Charging works and the board kept reporting through both transitions
  with no reset (the packet id carried on).
- On USB the chip's supply sits about 0.6 V below the cell, because it is
  fed through the transistor's body diode. At 3.2 V it is already below
  the 3.3 V the chip's regulator and the VCC regulator are meant to
  deliver, and it would be lower with a flatter cell. This is the reason
  to fit a low-leakage diode instead of leaving the position empty.
- The die temperature rose from 23.75 to 28 C during 4 minutes of
  charging, so temperature readings are off while the charger runs.

## 2026-12-08 and 09: supply voltage sweep, low battery

Board A (pull-up and USB supply diode removed), fed on B+ and B- from an
Agilent E3640A bench supply under computer control, DMM7510 in series on
the 100 mA range (1 mA range for System OFF), NPLC 5. Idle figures are the
median of the readings at each step, which leaves out the report bursts.

### Idle current against supply voltage

Firmware as merged in #15, 75 s per step going down, then back to 3.7 V.
The System OFF column is a diagnostic build that sends one report and
then switches the chip off.

| Supply | Firmware idle | System OFF |
|---|---|---|
| 4.2 to 3.40 V | 3.7 to 3.8 uA | 0.77 uA |
| 3.38 to 3.32 V | 51 uA | 47 to 49 uA |
| 3.30 V | 260 uA | 47 uA |
| 3.26 V | 455 uA | 46 uA |
| 3.2 V | 466 uA | 44 uA |
| 3.0 V | 459 uA | 39 uA |
| 2.4 V | 443 uA | 23 uA |
| 2.0 V | 422 uA | 14 uA |
| 1.7 V | 352 uA | 9 uA |

What this shows:

- Below 3.38 V the module draws about 50 uA in any state, and the running
  firmware draws about 450 uA below 3.3 V. Going back up, the 50 uA step
  only clears at 3.50 V.
- The chip's first regulator is set to 3.3 V (UICR REGOUT0 reads 5; the
  diagnostic reported it). The steps sit at that voltage, so the likely
  cause is this regulator running out of headroom. Not confirmed by
  changing the setting.
- The firmware never reset. It reported at every step down to 1.7 V and
  carried on when the supply went back to 3.7 V, so nothing but a
  cut-off stops it draining a flat cell.
- The reported supply voltage read 15 to 35 mV below the bench supply's
  own measurement at every step from 4.2 to 1.7 V.
- System OFF removes the 450 uA but not the 50 uA. A firmware cut-off
  therefore slows the drain of a flat cell by about ten times; it does
  not stop it. Use a protected cell.

### Low-battery cut-off

Firmware with the cut-off: after three reports in a row under 3400 mV,
with no USB power, it switches the chip off (System OFF). Same setup; the
bench supply stepped by script.

| Step | Reports | Idle current |
|---|---|---|
| 3.7 V, 130 s | 3670 to 3680 mV | 4.3 uA |
| 3.45 V, 140 s | 3420 to 3435 mV | 4.1 to 4.3 uA |
| 3.30 V for 65 s, then 3.7 V | One at 3270 mV, then 3665 to 3680 mV; no shutdown | 260 uA, then 4.2 uA |
| 3.30 V, 330 s | Three at 3270 mV, then none | 260 uA, then 47 uA once off |
| 3.7 V, 150 s | None: stays off | 0.77 uA |
| Supply off 8 s, then 3.7 V | Restarts from packet id 0 | 4.3 uA |

Then, with the chip off and the supply at 3.7 V, USB was plugged in for
six minutes and unplugged:

- USB woke the chip. It restarted from packet id 0.
- On USB it reported 3045 to 3060 mV for six reports and did not switch
  off: readings on USB power do not count towards the cut-off. This
  module has no USB supply diode, so on USB its supply sits about 0.65 V
  below the cell. The charger put 113 mA into the bench supply.
- After unplugging it carried on, reporting 3670 to 3690 mV at 4.1 uA.

Idle read 4.1 to 4.3 uA in this run against 3.8 uA in the sweep the day
before, on the same setup. Cause not found.

### Option not taken: lower the chip's regulator setting

Setting REGOUT0 below 3.3 V should move both steps down with it. It was
not tried, because it is hard to undo:

- REGOUT0 is in the UICR, which is flash. A plain write can only clear
  bits, so from 3.3 V (5) the firmware can reach 3.0 V (4), 2.1 V (1) or
  1.8 V (0). After 3.0 V only 1.8 V is left.
- Going back up needs the UICR erased. A debug probe does this safely.
  Firmware can also do it (save the UICR, erase, write it back), but the
  UICR also holds the bootloader's address, and a power loss between
  the erase and the rewrite can leave a board that only a probe recovers.
- It lowers the I/O voltage for everything on the carrier. At 2.1 V the
  module's blue LED no longer lights.

Revisit this if a debug probe is on hand, or if the 50 uA below 3.38 V
turns out to matter.


## 2026-12-14: firmware from four open pull requests

Board A (pull-up and USB supply diode removed), bare module, fed at 3.7 V
on B+ and B- from the Agilent E3640A (limit 0.2 A), USB unplugged, DMM7510
in series. Each firmware is the CI build of its pull request, flashed
through the UF2 bootloader, then measured from a cold boot on the supply.

- Bursts: current digitized on the 100 mA range at 5 kS/s for 190 s
  (330 s and 260 s for the slot prototype). Burst charge is the charge
  above the level between bursts, over the burst and 0.3 s either side.
- Idle: digitized on the 100 uA range at 1 kS/s for 75 s. The figure is
  the mean with the burst cut out, as on 2026-12-08.
- The cycle average is calculated: idle mean plus burst charge over
  61.5 s.
- One run each. The baseline is the firmware that was on the board before
  the first flash; which build that was is not recorded.

| Firmware | Idle mean | Charge per burst | Burst peak | Cycle average |
|---|---|---|---|---|
| Baseline, 0 dBm | 3.67 uA | 0.246 mC | 12.6 mA | 7.7 uA |
| #25, +8 dBm (b108c75) | 3.73 uA | 0.555 mC | 35.5 mA | 12.8 uA |
| #28, MCUboot (1f0c26a) | 3.69 uA | 0.246 mC | 12.6 mA | 7.7 uA |
| #27, USB window (5499ad3), cold boot | 3.71 uA | 0.246 to 0.247 mC | 12.6 mA | 7.7 uA |
| #27, after USB plugged in and removed | 3.70 uA | 0.246 to 0.247 mC | 12.6 mA | 7.7 uA |
| #29, slot prototype (3d08cf9), normal burst | 3.68 uA | 0.246 to 0.247 mC | 12.6 mA | - |
| #29, slot burst (every fourth report) | - | 0.366 and 0.370 mC | 12.6 mA | 8.2 uA |

Every burst figure is from three bursts that agreed to 0.001 mC, except
the slot burst (two) and the row after USB (two). The slot prototype's
cycle average is over four reports, three normal and one slot.

What this shows:

- Transmitting at +8 dBm costs 2.3 times the charge per burst and raises
  the cycle average by about 5 uA. Idle is unchanged.
- MCUboot does not change the idle current or the bursts. The charge of
  the extra start-up step at power-on was not captured.
- With the USB stack in the build, idle is unchanged from a cold boot and
  after USB has been plugged in and removed, so the stack lets go of the
  chip's clock and USB peripheral. The supply voltage was not recorded
  while USB was plugged in.
- A slot burst, with nothing connecting, takes 0.12 mC more than a normal
  burst (about 50 % more). At one slot in four that adds about 0.5 uA to
  the cycle average. The cost of an actual connection was not measured.
- The peaks of 12.6 mA at 0 dBm and 35.5 mA at +8 dBm are close to the
  nRF52840 data sheet's figures for the radio running from the chip's
  linear regulator (recalled, not checked against the data sheet). If the
  module's DC/DC converter can be enabled, burst charge should fall at
  both power levels. Not tried.

Not explained: twice, a single 0.34 s event of about 1.25 mA
(0.003 to 0.004 mC) appeared 19.6 s after a burst, once in the #27 run
after USB and once in the #29 run, each roughly 8.5 minutes after power
was applied. The other runs ended before that point, so it may be
present in every build.

While flashing #27 over USB: the serial port appeared as `1209:0001`, and
opening it at 1200 baud started the bootloader within about 4 s. After a
flash the port took about 2 s to appear once and about 23 s once, and
once it had not appeared after about 15 s when the board was reset.
Cause not found; the cable may have been moved.

## 2026-12-14: switching converters (DC/DC)

The nRF52840 has two regulators in series. REG0 takes the supply on VDDH
down to the 3.3 V rail, and REG1 takes that rail down to the 1.3 V the
core and radio use. Each can run as a linear regulator or as a switching
converter. Until now the firmware ran both as linear regulators, because
the Zephyr board definition for the module enables neither converter.

The vendor schematic shows inductors for both: 10 uH and 15 nH on DCC
(REG1), as in Nordic's reference circuit, and 3.3 uH on DCCH (REG0), where
I recall the reference using 10 uH (not checked against the datasheet).

Same set-up as the earlier measurements: board A, bare module, 3.7 V into
B+ and B-, DMM7510 in series, 0 dBm, three bursts after a cold boot and
then 75 s of idle. The first three builds are the same source and differ
only in the regulator setting.

| Build | Idle mean | Charge per burst | Burst peak | Cycle average |
|---|---|---|---|---|
| Both linear (measured earlier the same day) | 3.67 uA | 0.246 mC | 12.6 mA | 7.7 uA |
| REG1 switching | 3.73 uA | 0.164 mC | 7.6 mA | 6.4 uA |
| REG1 and REG0 switching | 3.76 uA | 0.193 mC | 8.7 mA | 6.9 uA |
| +8 dBm, both linear (pull request 25, measured earlier the same day) | 3.73 uA | 0.555 mC | 35.5 mA | 12.8 uA |
| +8 dBm, REG1 switching | 3.70 uA | 0.292 mC | 17.1 mA | 8.4 uA |

The cycle average is the idle mean plus the burst charge spread over the
61.5 s between bursts.

- REG1 as a converter cuts the burst charge by a third and costs nothing
  measurable at idle. The firmware now enables it.
- Adding REG0 as a converter makes the burst 18 % worse than REG1 alone.
  It stays linear. The cause is not confirmed. The step from 3.7 V to the
  rail is small, so a linear regulator loses little there, and the 3.3 uH
  inductor is smaller than the reference value.
- Only 3.7 V was measured. REG0 as a converter would do relatively better
  at 4.2 V and worse near the 3.4 V cut-off.
- At +8 dBm the gain is larger. REG1 as a converter roughly halves both
  the burst charge and the peak current. The +8 dBm rows use the firmware
  from pull request 25 (b108c75), which is not merged, built with the same
  regulator setting.
- The firmware as committed, with the setting in `app.overlay`, was
  measured afterwards in one run: 0.163 to 0.164 mC per burst, 7.6 mA
  peak and 3.53 uA idle. This matches the "REG1 switching" row, which
  came from a test build with the setting passed in as an extra overlay.
- Not measured: a fresh "both linear" run from the same build tree, and
  REG0 as a converter at +8 dBm.
- The USB link to the DMM dropped during the first REG0 run and the first
  +8 dBm run. The figures above are from the repeats. The samples recovered
  from the first REG0 run agree (0.192 mC).

## 2026-12-15: power control prototype with Zephyr's controller

Both runs below used an earlier version of power control, which worked
out its power from signal strength (`downlink.md`), and Zephyr's own
controller. The firmware is back on Nordic's controller and now sends
from an advertising set of its own. Slots now end after two scan requests
instead of three and are sent weaker than the other reports. None of this
has been measured since, so treat the charge per burst at each level as a
guide.

The power control prototype (`downlink.md`) needs Zephyr's own Bluetooth
controller in place of Nordic's SoftDevice Controller. This run checks
what that change costs by itself.

Board A, bare module, 3.7 V into B+ and B-, DMM7510 in series, cold boot,
one run of 330 s and then 75 s of idle. The build is `slot.conf` and
`power.conf` at commit 56269d0 (pull request 36), with the listener
address set to one that nothing uses. The node therefore answers no scanner, stays at +8 dBm, and
every slot runs its whole burst.

| Build | Idle mean | Normal burst | Slot burst | Burst peak | Cycle average |
|---|---|---|---|---|---|
| +8 dBm, SoftDevice Controller, no slots (2026-12-14) | 3.70 uA | 0.292 mC | - | 17.1 mA | 8.4 uA |
| +8 dBm, Zephyr's controller, slot unanswered | 3.76 uA | 0.281 to 0.282 mC | 0.330 mC | 17.2 mA | 8.5 uA |

The cycle average of the second row is over four reports, three normal
and one slot. The normal burst figure is from four bursts and the slot
figure from one.

- Zephyr's controller costs nothing extra: its normal burst takes
  slightly less charge than the SoftDevice Controller's, and idle is the
  same within the spread between runs.
- An unanswered slot takes 0.05 mC more than a normal burst, which adds
  about 0.2 uA to the average.
- The answered slot and the lower power levels are measured in the next
  section.

### Stepping down with a scanner that answers

Same board and setup, same commit, but the listener address is set to a
fixed scanner in the room that sends scan requests (a stand-in for the
Pi; the node heard it at -72 to -75 dBm in the bench test of the same
day). Cold boot, then seven captures of 330 s back to back, with a gap of
about 14 s between captures in which nothing is recorded, and 75 s of
idle at the end. The node starts at +8 dBm and steps down one level per
answered slot.

The power levels below are not read from the reports; they are the steps
of the level table in `power_control.c` matched to the burst peaks.

| Level | Normal burst | Burst peak |
|---|---|---|
| +7 dBm | 0.269 to 0.270 mC | 15.4 mA |
| +6 dBm | 0.255 mC | 14.3 mA |
| +5 dBm | 0.233 mC | 12.7 mA |
| +4 dBm | 0.222 mC | 11.9 mA |
| +3 dBm | 0.211 mC | 11.1 mA |
| +2 dBm | 0.198 mC | 10.2 mA |
| 0 dBm | 0.161 to 0.165 mC | 7.6 mA |
| -4 dBm | 0.146 mC | 6.5 mA |
| -8 dBm | 0.140 to 0.141 mC | 6.1 mA |

- The node reached -8 dBm after 32 minutes and stayed there through the
  one later slot in the capture. Idle at the end was 3.74 uA.
- Eight slots were captured (one more fell in a gap). Seven ended early
  and took 0.067 to 0.190 mC in 0.31 to 0.86 s. One, at +2 dBm, ran the
  whole 1.5 s and took 0.270 mC, yet the node still stepped down after
  it, so it had at least one reading.
- An answered slot costs less than a normal burst at every level seen
  except that one.
- Cycle average at -8 dBm, three normal bursts and the 0.082 mC slot of
  the last capture over 246 s, plus idle: 5.8 uA, against 8.5 uA for the
  same build held at +8 dBm. That is 2.7 uA or about a third less.
- At 0 dBm the same sum with a 0.1 mC slot gives about 6.1 uA.
- Below 0 dBm the gain is small: 0.02 mC per burst between 0 and -8 dBm.
- Not explained: two pulses of 0.9 mA and 0.002 mC between bursts, at
  about 9 and 35 minutes after power-on.
- This is one run with a scanner that is not Neko. The current has not
  been measured with a Pi.

## 2026-12-22: restarts brown out on USB without the supply diode

Board A (pull-up and USB supply diode removed), wired into the lamp of
`docs/light/README.md`, cell at 3.94 V, USB plugged into a computer.
Tektronix MSO2014, 10x probe. No current was measured.

| Probe point | At each restart asked for by firmware |
|---|---|
| B+ | Flat: 3.94 V mean, 3.84 V minimum (noise at 1 V/div), over more than 12 restarts |
| RST pad, which the chip pulls up to its 3.3 V rail | Ramps from 3.3 V to 1.6 V in about 0.45 ms, then jumps back. Below 1.7 V for about 30 us. Seen on 6 of 6 captures |

- The dip is the chip's brown-out reset. It clears the registers that
  are meant to survive a restart (GPREGRET, GPREGRET2, RESETREAS). RAM
  kept its contents every time.
- A test image that only restarts itself lost those registers on most
  restarts on board A (7 of 7 in one run, 3 of 5 and 7 of 8 in others).
  The same image on an unmodified module, on USB with no battery, kept
  them on 6 of 6.
- Switching the VCC regulator on before the restart made no difference.
- Cause: with the diode removed the chip is fed through a transistor's
  body diode on USB, about 0.6 V below the cell (2026-12-08 above). At
  3.94 V that leaves about 3.3 V in for 3.3 V out.
- Effect on the firmware: `usb_window_reset_once()` keeps its "already
  restarted" mark in GPREGRET2. With the mark cleared it restarts without
  end whenever it starts with USB plugged in, which is after every flash.
  The request to restart into the bootloader is lost the same way.
- On the battery alone the module runs normally. So does one that starts
  on the battery and is plugged in afterwards, since it never restarts
  itself.
- Not measured: how low the cell can be before this happens with the
  diode fitted, and whether it happens outside the lamp.

Decision: the original diode goes back on board A. It leaks about 50 uA,
so it is to be replaced by a low-leakage part, which is not chosen yet.

## 2026-12-23: the lamp's standby current and low-battery restart

The whole lamp of `docs/light/README.md`: lamp board with U2 removed,
board A (P0.13 pull-up removed, original USB supply diode refitted)
wired in, battery disconnected. Fed on the lamp board's B+ and B- from
the Agilent E3640A, 0.5 A limit, DMM7510 in series on the 100 mA range,
digitized at 5 kS/s. CI's lamp build from develop (f7bfea1), every
report connectable. Room light, both USB ports unplugged, strips dark.
The pack's protection circuit was not in the path.

### Standby at 3.8 V

| Switch | At rest (median) | Mean over 100 s |
|---|---|---|
| Motion | 73 uA | 85 uA |
| Off (middle) | 72 uA | 82 uA |

- A report is 1.5 s of radio with a 17 mA peak and about 390 uC, every
  61.5 s: about 6 uA on average.
- Small events of about 2 uC came every few seconds, in both switch
  positions, with someone near the lamp. Taken to be the chip waking on
  the motion sensor's output. Under 1 uA in total.
- A second capture on the 1 mA range, 75 s, gave the same resting level
  (73 uA median).
- About 50 uA of the resting level is taken to be the diode's leak
  (2026-12-08 above). The split between module and lamp board was not
  measured.

### Low-battery restart

Switch in the middle throughout.

| Step | Result |
|---|---|
| Supply to 3.3 V | Three reports, 61.5 s apart, then no more activity |
| At rest at 3.3 V, before switching off | About 488 uA |
| Switched off, at 3.3 V | 98 uA |
| Supply back to 3.8 V | No activity for about five minutes; 71 uA |
| One press of the left button | Started at once and reported; next report 63 s later |

- The cut-off and the restart on a button work as designed.
- The 488 uA at 3.3 V matches the sweep of 2026-12-08 (about 450 uA
  below 3.3 V on the bare module).
- Switching the chip off saves under 2 uA at 3.8 V in this lamp: the
  diode and the lamp board draw the rest in any state.
- Not tried: waking with the right button or the switch, and a cut-off
  with the strips lit.
