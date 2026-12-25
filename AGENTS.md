# Agent instructions for Maneki

Guidance for AI coding agents working in this repository. Humans should
start with `README.md`.

## What this is

Maneki is a home-built home automation system.

- **Whisker**: battery-powered wireless sensor node. Custom carrier PCB
  around an nRF52840 Pro Micro board, running Zephyr firmware.
- **Neko**: the hub. Software on Raspberry Pi hardware that receives
  Whisker BLE advertisements.

`docs/architecture.md` is the plan and lists open questions. Most of it is
not built yet; check what exists before assuming a feature is there.

## Layout

| Path | Contents |
|---|---|
| `firmware/app/` | Whisker Zephyr application (`VERSION` holds the firmware version) |
| `firmware/boards/` | Board definitions, one per carrier PCB revision |
| `firmware/lib/` | Shared firmware code |
| `firmware/scripts/` | `make_uf2.py`, which makes the file to flash, and `release_files.py`, which gathers a release's files |
| `firmware/keys/` | Public half of the firmware signing key (the private half is a GitHub secret, `docs/releasing.md`) |
| `firmware/west.yml` | West manifest pinning the nRF Connect SDK |
| `hardware/` | KiCad projects (`carrier/`, `probe/`), `lib/` KiCad library, and `enclosure/` (build123d Python model) |
| `hub/` | Neko: Python package `neko` (`pyproject.toml`, `src/neko/`, `tests/`) |
| `app/` | iPhone app, SwiftUI (`project.yml` for XcodeGen; `app/README.md`) |
| `docs/` | `architecture.md`, `protocol.md`, `downlink.md` (proposal, not built), `pinout.md`, `power.md`, `releasing.md`, `light/` (lamp variant: plan, board reference and test results) |
| `scripts/` | Release and check scripts, and `pair-whisker.sh` (pair a Whisker with Neko) |
| `.github/workflows/` | CI: firmware build and release, hardware checks, hub and app tests, TestFlight upload, style, CodeQL |

## Workspace

This repository sits inside a west workspace. The parent folder holds the
nRF Connect SDK (`zephyr/`, `nrf/`, `modules/`, ...) fetched by
`west update`.

- Never edit, commit or format anything outside this repository. The SDK
  folders are third-party code.
- Run `west` commands from the workspace folder (the parent), not from
  inside the repository.

## Build

From the workspace folder, inside the nRF Connect SDK toolchain
environment:

```
west build -p -b promicro_nrf52840/nrf52840/uf2 maneki/firmware/app -d maneki/build/promicro_uf2
```

With `nrfutil`, prefix it with
`nrfutil sdk-manager toolchain launch --ncs-version <installed version> --`.
Then run `maneki/firmware/scripts/make_uf2.py <build folder>`: it checks the
images and writes `whisker.uf2`, the only file to flash. The flash layout is
in `firmware/app/partitions.dtsi`; the module's UF2 bootloader at 0xF4000 is
the way to recover a board, so nothing may write there.
Build output goes under `build/`, which is ignored by git.

If you change the SDK version in `firmware/west.yml`, change the toolchain
container tag in `.github/workflows/firmware.yml` to match; CI fails if
they differ.

## Checks to run before committing

```
git ls-files 'firmware/*.c' 'firmware/*.h' | xargs clang-format --dry-run --Werror
firmware/lib/bthome/tests/run.sh
firmware/lib/power_policy/tests/run.sh
firmware/lib/light_policy/tests/run.sh
python3 -m unittest discover firmware/scripts/tests
scripts/check-commit-format.sh origin/develop..HEAD
```

After any change under `hub/`, lint and test it (setup in `hub/README.md`):

```
cd hub && ruff check . && ruff format --check . && pytest
```

The listener's scanner needs Linux and root; it cannot be tested on a Mac.
Say whether it was run on a Pi.

After any change under `app/`, build it and run its tests in the simulator
(needs Xcode and XcodeGen, `app/README.md`):

```
cd app && xcodegen && xcodebuild test -project Maneki.xcodeproj \
  -scheme Maneki -destination 'platform=iOS Simulator,name=iPhone 14'
```

When the app reads a new or changed API field, change `hub/README.md`
and the app in the same pull request.

After any change under `hardware/`, also run the KiCad checks (commit the
KiCad files first; the script refuses a dirty tree):

```
scripts/release-hw.sh carrier
```

After any change to the enclosure, or to the board's outline, connectors
or component heights, rebuild the enclosure and its fit check (needs the
packages in `hardware/enclosure/requirements.txt`):

```
scripts/build-enclosure.sh
```

- C code follows Zephyr style (`.clang-format`). Run `clang-format -i` on
  files you touch instead of formatting by hand.
- Build the firmware after any change under `firmware/`.
- Report what you actually ran. If you could not build or test something,
  say so.

## Git workflow

- **Never push.** The repository owner does every push. Commit locally and
  say which branch is ready.
- **Never commit to `develop` or `main`.** Both are protected. Create a
  branch from the latest `origin/develop`.
- **Do not stack branches.** Pull requests into `develop` are
  squash-merged, so a branch built on another open branch will conflict.
- **`main` is for releases only**, reached by a merge commit from
  `develop`. Do not tag or create GitHub Releases unless asked.
- One logical change per pull request.

### Commit messages and pull request titles

Conventional Commits, checked by CI: `type(scope): summary`, at most 72
characters.

- Types: `feat`, `fix`, `docs`, `ci`, `build`, `refactor`, `test`, `chore`.
- Scopes (optional): `fw`, `hw`, `hub`, `app`.
- Breaking change: `!` after the scope, e.g. `feat(fw)!: ...`.
- The pull request title becomes the commit subject on `develop`, so it
  must follow the same format.

Full rules, versioning and the release procedure are in
`docs/releasing.md`.

## Hardware design files

- KiCad projects are edited with the KiCad version pinned in
  `.github/workflows/hardware.yml`. Newer versions rewrite the file format;
  do not upgrade files as a side effect of another change.
- The revision lives in the title block of both the schematic and the
  board, and they must match. The silkscreen uses `${REVISION}`, so it
  follows the title block.
- Do not hand-edit `.kicad_sch` or `.kicad_pcb` beyond trivial text
  changes; anything structural must be opened and saved in KiCad and must
  pass `scripts/release-hw.sh`.
- `*.kicad_prl` is per-user state and is ignored.

## Keeping things consistent

- **Protocol**: `docs/protocol.md` is the contract between Whisker and
  Neko. Change it in the same pull request as the code on either side.
- **Pinout**: update `docs/pinout.md` with any carrier pin change. A pinout
  change is a new hardware major version and needs a new board definition
  in `firmware/boards/`.
- **Versions**: do not bump `firmware/app/VERSION` or a hardware revision
  unless the task is a release.
- **Changelogs**: add user-visible changes under "Unreleased" in the
  matching `firmware/`, `hardware/`, `hub/` or `app/` `CHANGELOG.md`.
- **Power**: Whisker runs for years on a battery. Treat anything that
  keeps the chip awake, a peripheral powered, or the radio on as a design
  decision to call out, and record measurements in `docs/power.md`.

## Secrets

- Never commit tokens, firmware signing keys (`*.pem`, `*.key`) or
  `.claude/settings.local.json`.
- Do not print secret values into logs, commit messages or pull requests.
