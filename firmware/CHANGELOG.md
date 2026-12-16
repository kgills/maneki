# Firmware changelog

Newest first. One section per release tag.

## Unreleased

- Transmit power control. A node built with the address of Neko's
  listener (`CONFIG_WHISKER_NEKO_ADDRESS`) sends every fourth report as
  scannable, measures how strongly the listener's scan requests arrive,
  and sets its transmit power from that, between +8 and -20 dBm
  (`docs/downlink.md`). It answers that listener only. Its reports carry
  the power and the strength it measured. On the bench a node stepped
  down to -8 dBm and its average current fell from 8.5 to 5.8 uA. Without
  the address nothing changes: +8 dBm and no scan requests answered.
  `CONFIG_WHISKER_NEKO_TX_POWER` corrects for the listener's power and
  receiver; its default, 20 dBm, was measured with one Raspberry Pi Zero
  2 W and one bare module.
- The firmware now uses Zephyr's own Bluetooth controller in place of
  Nordic's SoftDevice Controller, which power control needs. Measured to
  draw no more current.
- Transmit at +8 dBm instead of the default 0 dBm, for range. With a node
  in another room, the Neko listener's median signal rose from -94 to
  -86 dBm, and it heard 29 of 29 reports against 29 of 30 at 0 dBm. A
  burst takes 0.292 mC instead of 0.164 mC and peaks at 17 mA instead of
  7.6 mA, which raises the average current of a bare module from 6.4 to
  8.4 uA (`docs/power.md`). Supported hardware: none yet. Tested on a bare
  module.
- Prototype, off by default: with `slot.conf` every fourth report accepts a
  connection, to measure how well Neko can connect. Connections are not
  protected, so it is not for nodes in use. It also turns on long radio
  packets, to measure the transfer rate.
- While USB power is present the module shows a USB serial port. Opening it
  at 1200 baud and closing it restarts the module into its UF2 bootloader,
  with no double-tap on reset. USB stays off on battery. The debug build
  does the same on the port that carries its log.
- MCUboot now starts the application, after the module's own UF2 bootloader.
  This prepares for wireless updates; there is no way to send one yet. The
  file to flash is now `whisker.uf2`. Images are signed with MCUboot's public
  sample key, which gives no protection.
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
- The chip's core and radio regulator (REG1) now runs as a switching
  converter. An advertising burst takes a third less charge (0.164 mC,
  down from 0.246 mC) and the average current of a bare module falls from
  7.7 uA to 6.4 uA (`docs/power.md`).
