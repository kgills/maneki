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
| `hub/` | Neko |
| `docs/` | Architecture, protocol, pinout, power measurements, release procedure |

## Tags

Each part versions independently: `fw-vX.Y.Z`, `hw-carrier-vX.Y`, `hub-vX.Y.Z`.
See [docs/releasing.md](docs/releasing.md) for the release procedure.

## Building the firmware

This repository lives inside a west workspace; the nRF Connect SDK is
downloaded beside it.

```
cd <workspace>                 # the folder that contains this repository
west init -l --mf firmware/west.yml maneki
west update
west build -p -b promicro_nrf52840/nrf52840/uf2 maneki/firmware/app -d maneki/build/promicro_uf2
```

Run the build inside the nRF Connect SDK toolchain environment, for example
`nrfutil sdk-manager toolchain launch --ncs-version <version> -- west build ...`.
The output for drag-and-drop flashing is `app/zephyr/zephyr.uf2` in the
build folder. CI builds the same target on every push to `develop`
(`.github/workflows/firmware.yml`).
