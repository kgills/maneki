# Firmware changelog

Newest first. One section per release tag.

## Unreleased

- Transmit at +8 dBm instead of the default 0 dBm, for range: with a
  node in another room the Neko listener heard it at -91 dBm median and
  missed 1 report in 11. The cost in burst current is not measured yet.
  Supported hardware: none yet. Tested on a bare module.
- BTHome v2 encoder library (`firmware/lib/bthome`) with tests that run on
  a PC.
- The application now broadcasts a report every 60 s as a short burst of
  BTHome advertisements: packet id, die temperature, supply voltage and
  firmware version. It runs on the bare module, with no carrier board.
  Supported hardware: none yet. Tested on a bare module.
- The normal build no longer has a serial port or logging, and UART0 is
  off. This cuts the idle current of a bare module from 2 mA to about
  105 uA (`docs/power.md`). Build with `debug.conf` for logs over USB.
- The firmware now holds the module's VCC regulator off through P0.13,
  which brings the idle current to about 50 uA. This needs the module's
  P0.13 pull-up removed (`docs/pinout.md`); an unmodified module idles at
  about 700 uA.
- Low-battery cut-off: after three reports in a row with the supply under
  3.4 V, the firmware switches the chip off. Plugging in USB or pressing
  reset starts it again. Below that voltage the module would otherwise
  draw about 450 uA (`docs/power.md`).
