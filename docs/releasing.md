# Release procedure

Firmware, hardware and hub release independently. Each release is a git tag
on `main` plus a GitHub Release holding the built artifacts.

| Part | Tag | Version lives in | Artifacts |
|---|---|---|---|
| Whisker firmware | `fw-vX.Y.Z` | `firmware/app/VERSION` | GitHub Release only |
| Hardware (per KiCad project) | `hw-<project>-vX.Y` | PCB silkscreen and KiCad title block | `hardware/fab/<project>-vX.Y/` and GitHub Release |
| Neko hub | `hub-vX.Y.Z` | hub package metadata | GitHub Release only |

## Version rules

**Firmware** (`X.Y.Z`)
- `X`: the advertisement format in `docs/protocol.md` changes incompatibly.
- `Y`: new feature or sensor; older hubs still decode what they did before.
- `Z`: fixes only.
- The firmware reports its version over the air so Neko knows what each node runs.

**Hardware** (`X.Y`)
- `X`: pinout or connector change. Needs a new board definition in
  `firmware/boards/`.
- `Y`: same pinout (layout fix, silkscreen, footprint tweak). Existing
  firmware runs unchanged.
- The version is printed on the silkscreen. A released revision is never
  regenerated or edited; fixes get a new version.

**Compatibility**: every firmware changelog entry lists the hardware
revisions it supports.

## Firmware release

1. Set the new version in `firmware/app/VERSION`.
2. Move the "Unreleased" notes in `firmware/CHANGELOG.md` under a heading
   for the new version, with the supported hardware revisions.
3. Commit, and confirm the working tree is clean.
4. Do a pristine build for each supported board revision.
5. Flash one physical node over USB and check: boots, advertises, reports
   the new version, sleep current matches `docs/power.md`.
6. Update a second node wirelessly from the previous release and confirm it
   comes back reporting the new version. A release that cannot be installed
   over the air from the last one is not shipped.
7. Tag and publish:
   ```
   git tag -a fw-vX.Y.Z -m "Whisker firmware X.Y.Z"
   git push origin main fw-vX.Y.Z
   gh release create fw-vX.Y.Z --title "Whisker firmware X.Y.Z" \
       --notes-file <notes> dist/fw-vX.Y.Z/*
   ```

The signing key for update images stays outside the repository. Losing it
means nodes in the field can no longer be updated wirelessly, so keep a
backup.

The exact build command and artifact list will be added here, with a
`scripts/release-fw.sh`, once the application and bootloader exist.

## Hardware release

Do this before ordering boards, so every physical board traces to a tag.

1. Set the version in the silkscreen and the KiCad title block.
2. Update `hardware/CHANGELOG.md` and `docs/pinout.md`.
3. Commit the KiCad files.
4. Export the fabrication outputs:
   ```
   scripts/release-hw.sh carrier v1.0
   ```
   This runs ERC and DRC, then writes gerbers, drill, placement, BOM,
   schematic PDF and STEP to `hardware/fab/carrier-v1.0/`, with the source
   commit recorded in `SOURCE_COMMIT`.
5. Open the gerber zip in a viewer and check it against the layout.
6. Commit the `hardware/fab/` folder, then tag and publish:
   ```
   git tag -a hw-carrier-v1.0 -m "Whisker carrier v1.0"
   git push origin main hw-carrier-v1.0
   gh release create hw-carrier-v1.0 --title "Whisker carrier v1.0" \
       --notes-file <notes> hardware/fab/carrier-v1.0/*
   ```
7. Upload that exact zip to the PCB house.
8. When boards arrive, record anything found during bring-up in
   `hardware/CHANGELOG.md` under "Unreleased" for the next revision.

Enclosure: export STL/3MF and STEP into `hardware/enclosure/`, commit them
with the CAD source, and attach them to the hardware release they fit.

## Hub release

1. Bump the version and update `hub/CHANGELOG.md`.
2. Run the tests.
3. Tag `hub-vX.Y.Z`, push, and create the GitHub Release.

A hub release that drops support for an older firmware protocol version
must say so in its changelog.
