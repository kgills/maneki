# Firmware changelog

Newest first. One section per release tag.

## Unreleased

## fw-v0.1.0 (2026-12-24)

First firmware release. A Whisker broadcasts a BTHome report every 60 s:
packet id, die temperature, supply voltage and firmware version.

Supported hardware: the bare nRF52840 Pro Micro module
(`promicro_nrf52840/nrf52840/uf2`) with its P0.13 pull-up removed
(`docs/pinout.md`). No carrier board revision is supported yet.

The release has three variants (`docs/releasing.md`):

- `plain`: reports only. Updates over USB.
- `slot`: also a connection slot in every fourth report, pairing with
  Neko and updates over Bluetooth from the paired Neko. A bench prototype:
  it costs power, measured in `docs/power.md`.
- `lamp`: the lamp variant, with `slot`'s updates and a slot in every
  report.

Flash the `.uf2` of the chosen variant once over USB; after that, `slot`
and `lamp` nodes can be updated with `neko-update rollout` (`hub/README.md`).

Changes since the start of the firmware:

- Pairing with Neko, in builds with `slot.conf`, the lamp variant
  included. LE Secure Connections with out-of-band data read from the
  node's USB serial port (`oob` command), so pairing is authenticated and
  needs physical access. One bond, kept across USB flashing. Updates then
  need an authenticated link, so only the paired device can send one
  (`docs/downlink.md`).
- Fixed, in `slot.conf` only: the connection could drop a few seconds
  into an update over Bluetooth (error 0x28). Flash is now erased a few
  milliseconds at a time, so the radio is not silent for a whole page
  erase.
- Lamp variant (`light.conf` with `light.overlay`, `docs/light/README.md`):
  the module runs a motion-activated lamp in place of its controller. On,
  off and motion modes, five brightness levels, three colour settings
  saved in flash, and a 60 s on-time after motion in the dark. After the
  low-battery cut-off a button press or a move of the switch starts it
  again. It reports like any other Whisker; the lamp's state is not in
  the reports yet. Other builds do not change.
- `CONFIG_WHISKER_CONNECT_EVERY` sets how often a report is connectable
  in builds with `slot.conf`: every fourth as before, every report in the
  lamp variant. Power control slots stay at every fourth report.
- CI signs builds with the Whisker key and MCUboot accepts only images
  signed with it (`docs/releasing.md`). Local builds still use MCUboot's
  public sample key. A node needs one USB flash of a CI build to switch.
- Prototype, in `slot.conf` only: firmware updates over the connection
  slot with MCUmgr, and a build that can receive updates confirms its own
  image after its first report, so MCUboot keeps it. On USB power, an
  update on trial restarts for USB only after confirming, not before.
  Only the paired Neko can send an update (pairing, above).
- Transmit power control. A node built with the address of Neko's
  listener (`CONFIG_WHISKER_NEKO_ADDRESS`) sends every fourth report
  10 dB weaker and checks whether the listener answers. While it does, the
  node lowers its power step by step, from +8 to -8 dBm for ordinary
  reports. Without an answer it repeats the report at full power and goes
  back up (`docs/downlink.md`). It answers that listener only, which must
  run `neko-listen --active`. Reports carry the power they were sent at.
  Without the address nothing changes: +8 dBm and no scan requests
  answered. Supported hardware: none yet. Tested on one bare module with a
  Raspberry Pi Zero 2 W.
- Every burst now goes out on one advertising set of the firmware's own,
  so that power control can see scan requests. The advertisements are
  unchanged: legacy ones, on Nordic's SoftDevice Controller.
- Transmit at +8 dBm instead of the default 0 dBm, for range. With a node
  in another room, the Neko listener's median signal rose from -94 to
  -86 dBm, and it heard 29 of 29 reports against 29 of 30 at 0 dBm. A
  burst takes 0.292 mC instead of 0.164 mC and peaks at 17 mA instead of
  7.6 mA, which raises the average current of a bare module from 6.4 to
  8.4 uA (`docs/power.md`). Supported hardware: none yet. Tested on a bare
  module.
- Prototype, off by default: with `slot.conf` every fourth report accepts a
  connection, to measure how well Neko can connect. It also turns on long
  radio packets, to measure the transfer rate. MCUmgr answers only the
  paired Neko (pairing, above).
- While USB power is present the module shows a USB serial port. Opening it
  at 1200 baud and closing it restarts the module into its UF2 bootloader,
  with no double-tap on reset. USB stays off on battery. The debug build
  does the same on the port that carries its log.
- MCUboot now starts the application, after the module's own UF2 bootloader,
  for updates over Bluetooth. The file to flash is now `whisker.uf2`. Images
  are signed with the Whisker key (above).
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
