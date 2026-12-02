# Maneki

A home-built home automation system.

- **Whisker** — small battery-powered wireless sensor node (nRF52840 Pro Micro on a custom carrier PCB).
- **Neko** — the hub: listens for Whisker BLE advertisements and publishes them to MQTT.

## Layout

| Path | Contents |
|---|---|
| `firmware/app/` | The Whisker Zephyr application; sensor variants are build configurations, not copies |
| `firmware/boards/` | Board definitions, one per carrier PCB revision |
| `firmware/lib/` | Shared firmware code (e.g. BTHome encoder) |
| `hardware/carrier/` | Whisker carrier PCB (KiCad) |
| `hardware/probe/` | PCB leak-probe strip (KiCad) |
| `hardware/enclosure/` | Enclosure CAD source and exported print files |
| `hardware/fab/` | Exact files sent to the PCB house, one folder per ordered revision |
| `hub/` | Neko |
| `docs/` | Architecture, protocol, pinout, power measurements, release procedure |

## Tags

Each part versions independently: `fw-vX.Y.Z`, `hw-carrier-vX.Y`, `hub-vX.Y.Z`.
See [docs/releasing.md](docs/releasing.md) for the release procedure.
