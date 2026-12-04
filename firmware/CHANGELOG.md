# Firmware changelog

Newest first. One section per release tag.

## Unreleased

- BTHome v2 encoder library (`firmware/lib/bthome`) with tests that run on
  a PC.
- The application now broadcasts a report every 60 s as a short burst of
  BTHome advertisements: packet id, die temperature, supply voltage and
  firmware version. It runs on the bare module, with no carrier board.
  Supported hardware: none yet; not tested on a real module.
