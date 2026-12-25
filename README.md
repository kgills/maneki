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
| `hardware/lib/` | Project KiCad symbol and footprint library |
| `hardware/probe/` | PCB leak-probe strip (KiCad) |
| `hardware/enclosure/` | Printed enclosure, as a parametric build123d (Python) model |
| `hub/` | Neko, a Python package; see `hub/README.md` |
| `app/` | The iPhone app; see `app/README.md` |
| `docs/` | Architecture, protocol, pinout, power measurements, release procedure, and the plan for a light variant |
| `AGENTS.md` | Instructions for AI coding agents (`CLAUDE.md` imports it) |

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
Then make the file for drag-and-drop flashing, `whisker.uf2` in the build
folder. It holds MCUboot and the signed application:

```
maneki/firmware/scripts/make_uf2.py <build folder>
```

CI builds the same target on every push to `develop`
(`.github/workflows/firmware.yml`).

While USB power is present the firmware shows a serial port. Opening it at
1200 baud and closing it restarts the module into its bootloader, so that the
drive appears without a double-tap on reset. On a Mac, with the port's name
from `ls /dev/cu.usbmodem*`:

```
stty -f /dev/cu.usbmodemXXXX 1200
```

The normal build prints nothing there, to keep the idle current low. For log
output over the USB serial port, add `-- -DEXTRA_CONF_FILE=debug.conf` to
the `west build` command. The 1200-baud restart works there too. Do not run a
debug build from a battery.

## Continuous integration

| Workflow | Runs on | Checks |
|---|---|---|
| Firmware | Firmware changes | Builds the Whisker firmware in Nordic's toolchain container, and runs the firmware library's unit tests |
| Hardware | Hardware changes | ERC, DRC, schematic/board parity and revision consistency for each KiCad project in KiCad's container; exports fabrication outputs as a build artifact. Then builds the enclosure and checks it for collisions with the board's 3D model |
| Hub | Hub changes | Lints (ruff) and tests (pytest) Neko on Python 3.10 and 3.13 |
| Style | Every pull request and push to `develop` | C formatting against `.clang-format` (Zephyr style); commit subjects and pull request title against the convention in `docs/releasing.md` |
| CodeQL | Every pull request, pushes to `develop` and `main`, weekly | Security analysis of the C sources and the workflow files |

To check locally before pushing:

```
git ls-files 'firmware/*.c' 'firmware/*.h' | xargs clang-format --dry-run --Werror
firmware/lib/bthome/tests/run.sh    # firmware library unit tests
(cd hub && ruff check . && ruff format --check . && pytest)    # hub; see hub/README.md
scripts/check-commit-format.sh origin/develop..HEAD
scripts/release-hw.sh carrier        # KiCad checks and export, to dist/
scripts/build-enclosure.sh           # enclosure build and fit check, to dist/enclosure/
```
